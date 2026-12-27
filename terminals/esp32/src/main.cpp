#include <Arduino.h>
#include <WiFi.h>
#include <Preferences.h>
#include <atomic>
#include "panel.h"
#include "transport.h"
#include "audio.h"

// Only the UI task touches LVGL. Polling continues during speech and playback.
struct Display {
    char room[96], text[384], status[96];
    uint32_t color;
    bool quiet, motion;
};
struct Grant {
    char cookie[96], id[48], projection[24];
    uint32_t generation, stamp;
    bool talk, wake;
};
struct Reply {
    char text[400], projection[24];
    uint32_t generation, stamp, lifetime;
};
QueueHandle_t displays,grants,replies;
std::atomic<bool> tap(false),reading(true),speaking(false),listening(false),online(false);
std::atomic<int> dim(0);
Preferences prefs;
bool audioOK;
constexpr uint32_t BLUE=0x4fd6ff,ORANGE=0xffaf42,RED=0xff4e43,GREEN=0x59ffa4;

void show(const char* room,const char* text,const char* status,uint32_t color=BLUE,bool quiet=false,bool motion=false){
    Display d={};
    strlcpy(d.room,room,sizeof d.room);strlcpy(d.text,text,sizeof d.text);strlcpy(d.status,status,sizeof d.status);
    d.color=color;d.quiet=quiet;d.motion=motion;xQueueOverwrite(displays,&d);
}
void lockScreen(Grant& grant,const char* line){
    grant.talk=grant.wake=false;grant.generation++;grant.id[0]=0;
    xQueueOverwrite(grants,&grant);tap=false;online=false;
    show("J A R V I S",line,"B1",0xaabdcf);
}
void network(void*){
    Link link;
    String cookie=prefs.getString("cookie",""),pending;
    Grant g={};bool restart=true;
    uint32_t sent=0;
    char label[16]={};
    for(;;){
        delay(1500);
        if(!WiFi.isConnected()){
            routeIP=0;lockScreen(g,"WLAN getrennt");restart=true;
            continue;
        }
        if(!routeIP.load()){
            lockScreen(g,"Suche JARVIS ...");restart=true;
            IPAddress found=findB1();
            if(!localIP(found))continue;
            routeIP=uint32_t(found);
            configTime(0,0,found.toString().c_str()); // local NTP only
        }
        if(!cookie.length()){
            if(pending.length()&&millis()-sent>120000)pending="";
            if(!pending.length()){
                lockScreen(g,"Zum Koppeln tippen");
                tap=false;
                while(!tap.exchange(false)&&WiFi.isConnected())delay(60);
                if(!WiFi.isConnected())continue;
                if(link.post("request","","{}")!=200||!link.ticket.startsWith("__Host-b1request=")){
                    show("J A R V I S","B1, Uhrzeit und CA pruefen","Anfrage fehlgeschlagen");
                    delay(3000);continue;
                }
                pending=link.ticket;sent=millis();
                strlcpy(label,link.doc["label"]|"",sizeof label);
            }
            show("Kopplung",label,"Auf B1 vergleichen");
            int code=link.post("claim",pending,"{}");
            if(code==403){pending="";continue;}
            if(code!=200||link.doc["waiting"]==true)continue;
            pending="";
            if(!link.ticket.startsWith("__Host-b1view="))continue;
            cookie=link.ticket;
            if(link.doc["fixed"]==true)prefs.putString("cookie",cookie);
            restart=false;
        }
        char payload[138];
        snprintf(payload,sizeof payload,
            "{\"client\":\"esp32\",\"build\":1,\"audio\":\"%s\",\"restart\":%s}",
            !audioOK?"blocked":speaking||listening?"busy":g.wake?"ready":"off",restart?"true":"false");
        int code=link.post("poll",cookie,payload);
        if(code!=200||link.doc["locked"]==true){
            restart=true;
            if(code==403){cookie="";prefs.remove("cookie");}
            lockScreen(g,code==200?"Warte auf B1-Freigabe":code==403?"Kopplung beendet":"B1 offline");
            continue;
        }
        restart=false;
        auto& root=link.doc;
        auto view=root["view"].as<JsonObject>();
        auto feed=root["feed"].as<JsonObject>();
        auto place=!view.isNull()?view:!feed.isNull()?feed:root["station"].as<JsonObject>();
        if(place.isNull()){lockScreen(g,"Warte auf Freigabe");continue;}
        const char* id=root["grant"]|"";
        bool talk=audioOK&&root["talk"]==true,wake=talk&&root["handsfree"]==true;
        if(strcmp(g.id,id)||g.talk!=talk||g.wake!=wake){
            g.generation++;tap=false;
        }
        strlcpy(g.id,id,sizeof g.id);strlcpy(g.cookie,cookie.c_str(),sizeof g.cookie);
        strlcpy(g.projection,root["projection"]|"",sizeof g.projection);
        g.talk=talk;g.wake=wake;g.stamp=millis();
        xQueueOverwrite(grants,&g);online=true;
        const char* mode=root["operatingMode"]|"normal";
        bool quiet=!strcmp(mode,"quiet"),alarm=!strcmp(mode,"alarm");
        uint32_t color=alarm?RED:quiet?GREEN:!strcmp(mode,"learning")?ORANGE:BLUE;
        String line=view["title"]|"";
        if(view["steps"][0].is<const char*>())line+="\n"+String(view["steps"][0].as<const char*>());
        if(!line.length()){
            for(JsonObject row:feed["values"].as<JsonArray>()){
                if(line.length()>85)break;
                if(line.length())line+="\n";
                line+=String(row["value"].as<float>(),1)+" "+String(row["unit"]|"");
            }
        }
        if(root["notice"].is<const char*>())line=root["notice"].as<const char*>();
        if(!line.length())line="J A R V I S";
        show(place["room"]|"B1",line.c_str(),wake?(root["wakePhrase"]|"Bereit"):talk?"Zum Sprechen tippen":"Verbunden",
             color,quiet,alarm||feed["hints"]==true||root["notice"].is<const char*>());
    }
}

bool current(uint32_t generation){
    Grant now={};
    return xQueuePeek(grants,&now,0)&&now.talk&&now.generation==generation&&millis()-now.stamp<7000;
}
void reply(uint32_t generation,const char* text,const char* projection="",uint32_t lifetime=20000){
    Reply r={};r.generation=generation;r.stamp=millis();strlcpy(r.text,text,sizeof r.text);
    strlcpy(r.projection,projection,sizeof r.projection);r.lifetime=lifetime;
    xQueueOverwrite(replies,&r);
}
void voice(void*){
    Link link;
    auto clip=(int16_t*)ps_malloc(320000);
    auto json=(char*)ps_malloc(426720);
    if(!clip||!json){vTaskDelete(nullptr);return;}
    Grant g={};
    bool capturing=false;
    for(;;){
        delay(10);
        bool allowed=xQueuePeek(grants,&g,0)&&current(g.generation);
        bool manual=allowed&&tap.exchange(false);
        if(!allowed||(!g.wake&&!manual)){
            if(capturing){i2s_stop(I2S_NUM_0);capturing=false;}
            delay(80);continue;
        }
        if(!capturing){
            if(i2s_start(I2S_NUM_0)!=ESP_OK){delay(150);continue;}
            capturing=true;
            // Discard the old DMA period before accepting the next grant.
            if(!sound::read(clip,2048))continue;
        }
        auto valid=[&](){return current(g.generation);};
        size_t used=0;
        if(!manual){
            // Four consecutive 80 ms frames for B1's existing wake detector.
            if(!sound::read(clip,5120)||!sound::packet(json,clip,5120,false)||!valid())continue;
            if(link.post("wake",g.cookie,json)!=200||link.doc["awake"]!=true||!valid())continue;
            used=min(3u,link.doc["tail"].as<unsigned>())*1280;
            memmove(clip,clip+5120-used,used*2);
        }
        listening=true;if(dim==1)dim=0;
        int silence=0;bool heard=false;
        while(used<160000&&valid()){
            if(!sound::read(clip+used,1280))break;
            if(sound::speech(clip+used,1280)){heard=true;silence=0;}else ++silence;
            used+=1280;
            if((heard&&silence>12)||(!heard&&silence>56)||tap.exchange(false))break;
        }
        listening=false;
        i2s_stop(I2S_NUM_0);capturing=false;
        if(!heard||used<16000||!valid()||!sound::packet(json,clip,used,reading.load()))continue;
        reply(g.generation,"Stimme wird geprueft");
        if(link.post("voice",g.cookie,json,60000)!=200){
            reply(g.generation,"Keine bestaetigte Anfrage");continue;
        }
        if(!valid())continue;
        auto& result=link.doc;
        const char* action=result["screen"]|"";
        if(!strcmp(action,"read"))reading=true;
        if(!strcmp(action,"mute"))reading=false;
        if(!strcmp(action,"dim"))dim=1;
        if(!strcmp(action,"bright"))dim=2;
        if(!strcmp(action,"auto"))dim=0;
        String text=result["text"]|"";
        if(!strcmp(action,"options"))text=reading?"Vorlesen an":"Vorlesen aus";
        JsonObject part=result["drawing"]["parts"][0];
        if(!part.isNull()){
            const char* projection=result["drawing"]["display"]|"";
            float seconds=result["drawing"]["seconds"]|0.0f;
            if(!*projection||seconds<=0||!result["drawing"]["compact"].as<bool>())continue;
            text=part["name"].as<String>()+"\n";
            for(float size:part["size"].as<JsonArray>())text+=String(size,1)+" ";
            text+="mm";
            reply(g.generation,text.c_str(),projection,uint32_t(1000*min(seconds,20.0f)));
            continue;
        }
        reply(g.generation,text.c_str());
        const char* audio=result["audio"]|"";
        if(reading&&*audio&&valid()){
            speaking=true;sound::play(const_cast<char*>(audio),valid);speaking=false;
        }
    }
}

String serialLine(){
    String line;
    while(true){
        panel::tick();delay(5);
        if(!Serial.available())continue;
        int c=Serial.read();
        if(c=='\n')return line;
        if(c!='\r'&&line.length()<64)line+=char(c);
    }
}
void setup(){
    Serial.begin(115200);panel::begin();
    if(!psramFound()||ESP.getPsramSize()<7500000){
        panel::show("Hardware","8 MB PSRAM erforderlich","",RED);
        while(true){panel::tick();delay(15);}
    }
    heap_caps_malloc_extmem_enable(2048);
    prefs.begin("jarvis",false);
    // GPIO 0 is also the BOOT strap. Hold it only after the logo appears.
    panel::show("J A R V I S","Start","",BLUE);
    for(int i=0;i<100;i++){panel::tick();delay(15);}
    if(!digitalRead(panel::BUTTON)){prefs.clear();WiFi.disconnect(true,true);}
    if(prefs.getString("host","")!=B1_HOST){
        prefs.remove("cookie");prefs.putString("host",B1_HOST);
    }
    if(!prefs.isKey("ssid")){
        panel::show("WLAN","USB 115200\nSSID, dann Passwort","Je eine Zeile",BLUE);
        String ssid=serialLine(),pass=serialLine();
        if(!ssid.length()||ssid.length()>32||pass.length()>63)ESP.restart();
        prefs.putString("pass",pass);prefs.putString("ssid",ssid);
    }
    WiFi.persistent(false);WiFi.mode(WIFI_STA);WiFi.setAutoReconnect(true);
    WiFi.begin(prefs.getString("ssid").c_str(),prefs.getString("pass").c_str());
    grants=xQueueCreate(1,sizeof(Grant));displays=xQueueCreate(1,sizeof(Display));replies=xQueueCreate(1,sizeof(Reply));
    if(!grants||!displays||!replies)ESP.restart();
    audioOK=sound::install(I2S_NUM_0,true)&&i2s_stop(I2S_NUM_0)==ESP_OK&&sound::install(I2S_NUM_1,false);
    if(xTaskCreate(network,"b1-poll",12288,nullptr,1,nullptr)!=pdPASS)ESP.restart();
    if(audioOK&&xTaskCreate(voice,"b1-audio",14336,nullptr,1,nullptr)!=pdPASS)ESP.restart();
}

void loop(){
    static Display d={};static Reply r={};static bool pressed=false;
    static uint32_t live=millis(),painted=0;
    panel::tick();
    bool down=panel::down();
    if(down&&!pressed){tap=true;live=millis();if(dim==1)dim=0;}
    pressed=down;
    if(millis()-painted>200){
        painted=millis();xQueuePeek(displays,&d,0);xQueuePeek(replies,&r,0);
        Grant g={};xQueuePeek(grants,&g,0);
        bool visible=current(r.generation)&&millis()-r.stamp<r.lifetime&&
                     (!r.projection[0]||!strcmp(r.projection,g.projection));
        if(d.motion||listening||speaking)live=millis();
        if(online&&millis()-g.stamp>=7000)panel::show("J A R V I S","B1 offline","",0xaabdcf);
        else if(d.color)panel::show(d.room,listening?"Ich hoere zu":(visible?r.text:d.text),
                                     speaking?"Sprachausgabe":d.status,d.color);
        bool low=dim==1||(dim==0&&millis()-live>(d.quiet?18000:120000));
        ledcWrite(0,low&&d.color!=RED?24:210);
    }
    delay(16);
}

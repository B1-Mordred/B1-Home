#pragma once
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <ArduinoJson.h>
#include "station.local.h"

// Each task has its own HTTPS connection. Only one opaque host cookie ever
// leaves the device, even when replacing a pending request with a paired one.
class Link {
    WiFiClientSecure tls;
    HTTPClient http;
    char *bytes=nullptr;
    size_t capacity=0;
public:
    DynamicJsonDocument doc{98304};
    String ticket;
    Link(){tls.setCACert(B1_CA);tls.setHandshakeTimeout(5);}
    int post(const char* op,const String& cookie,const char* json,uint16_t timeout=5000){
        doc.clear();ticket="";
        http.setReuse(true);http.setConnectTimeout(4000);http.setTimeout(timeout);
        http.setFollowRedirects(HTTPC_DISABLE_FOLLOW_REDIRECTS);
        if(!http.begin(tls,String("https://" B1_HOST ":8843/view/")+op))return -1;
        const char* headers[]={"Set-Cookie"};http.collectHeaders(headers,1);
        http.addHeader("Origin","https://" B1_HOST ":8843");
        http.addHeader("Content-Type","application/json");
        if(cookie.length()){
            http.addHeader("Cookie",cookie);
            http.addHeader("X-View",cookie.startsWith("__Host-b1request=")?"@pending":"@paired");
        }
        int code=http.POST((uint8_t*)json,strlen(json));
        if(code!=200){http.end();return code;}
        String set=http.header("Set-Cookie");
        if(set.startsWith("__Host-b1request=")||set.startsWith("__Host-b1view=")){
            int end=set.indexOf(';');
            if(end>0&&end<96)ticket=set.substring(0,end);
        }
        int len=http.getSize();
        if(len<=0||len>(!strcmp(op,"voice")?2750000:180000)){http.end();return -1;}
        if(capacity<size_t(len+1)){
            free(bytes);capacity=len+1;bytes=(char*)ps_malloc(capacity);
            if(!bytes){capacity=0;http.end();return -1;}
        }
        auto& stream=http.getStream();
        size_t used=stream.readBytes(bytes,len);
        http.end();
        if(used!=size_t(len))return -1;
        bytes[len]=0;
        return deserializeJson(doc,bytes,used)?-1:200;
    }
};

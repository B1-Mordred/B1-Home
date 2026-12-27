#pragma once
#include <Arduino.h>
#include <SPI.h>
#include <Wire.h>
#include <lvgl.h>

// ESP32-S3 N8R8, ST7789 240 x 320 portrait, FT6x36 (optional).
namespace panel {
constexpr int CS=10, DC=9, RST=14, LED=13, BUTTON=0;
static lv_obj_t *ring,*title,*body,*status;
static lv_disp_draw_buf_t drawBuffer;
static lv_disp_drv_t driver;
static lv_color_t pixels[240*12];

void cmd(uint8_t op,const uint8_t* bytes=nullptr,int len=0){
    digitalWrite(DC,LOW); SPI.transfer(op); digitalWrite(DC,HIGH);
    if(len) SPI.writeBytes(bytes,len);
}
void flush(lv_disp_drv_t* d,const lv_area_t* r,lv_color_t* colors){
    uint8_t x[]={0,uint8_t(r->x1),0,uint8_t(r->x2)};
    uint8_t y[]={uint8_t(r->y1>>8),uint8_t(r->y1),uint8_t(r->y2>>8),uint8_t(r->y2)};
    digitalWrite(CS,LOW); cmd(0x2a,x,4);cmd(0x2b,y,4);cmd(0x2c);
    SPI.writeBytes(reinterpret_cast<uint8_t*>(colors),lv_area_get_size(r)*2);
    digitalWrite(CS,HIGH);lv_disp_flush_ready(d);
}
lv_obj_t* label(int y,int h,const lv_font_t* font){
    auto obj=lv_label_create(lv_scr_act());
    lv_obj_set_size(obj,224,h);lv_obj_set_pos(obj,8,y);
    lv_obj_set_style_text_font(obj,font,0);
    lv_obj_set_style_text_align(obj,LV_TEXT_ALIGN_CENTER,0);
    lv_obj_set_style_text_color(obj,lv_color_hex(0xc5efff),0);
    lv_label_set_long_mode(obj,LV_LABEL_LONG_DOT);
    lv_label_set_text(obj,"");
    return obj;
}
void begin(){
    pinMode(BUTTON,INPUT_PULLUP);
    for(int pin:{CS,DC,RST})pinMode(pin,OUTPUT);
    digitalWrite(CS,HIGH);digitalWrite(RST,LOW);delay(30);
    digitalWrite(RST,HIGH);delay(150);
    ledcSetup(0,12000,8);ledcAttachPin(LED,0);ledcWrite(0,200);
    SPI.begin(12,-1,11,CS);SPI.beginTransaction(SPISettings(40000000,MSBFIRST,SPI_MODE0));
    digitalWrite(CS,LOW);cmd(0x11);delay(130);
    uint8_t color=0x55;cmd(0x3a,&color,1);cmd(0x21);cmd(0x29);digitalWrite(CS,HIGH);
    Wire.begin(8,7);Wire.setTimeOut(10);
    lv_init();lv_disp_draw_buf_init(&drawBuffer,pixels,nullptr,240*12);
    lv_disp_drv_init(&driver);driver.hor_res=240;driver.ver_res=320;
    driver.flush_cb=flush;driver.draw_buf=&drawBuffer;lv_disp_drv_register(&driver);
    lv_obj_set_style_bg_color(lv_scr_act(),lv_color_hex(0x020810),0);
    title=label(12,26,&lv_font_montserrat_18);
    ring=lv_spinner_create(lv_scr_act(),1900,110);
    lv_obj_set_size(ring,100,100);lv_obj_set_pos(ring,70,44);
    lv_obj_set_style_arc_color(ring,lv_color_hex(0x11375f),LV_PART_MAIN);
    lv_obj_set_style_arc_width(ring,4,LV_PART_MAIN);
    lv_obj_set_style_arc_width(ring,6,LV_PART_INDICATOR);
    body=label(159,112,&lv_font_montserrat_18);status=label(286,28,&lv_font_montserrat_14);
}
void show(const char* heading,const char* detail,const char* footer,uint32_t color){
    lv_obj_set_style_arc_color(ring,lv_color_hex(color),LV_PART_INDICATOR);
    lv_label_set_text(title,heading);lv_label_set_text(body,detail);lv_label_set_text(status,footer);
}
bool down(){
    if(!digitalRead(BUTTON))return true;
    Wire.beginTransmission(0x38);Wire.write(2);
    if(Wire.endTransmission(false)!=0)return false;
    return Wire.requestFrom(0x38,1)==1 && (Wire.read()&15)>0;
}
void tick(){
    static uint32_t last=millis();
    uint32_t now=millis();lv_tick_inc(now-last);last=now;lv_timer_handler();
}
}

#pragma once
#include <driver/i2s.h>
#include <mbedtls/base64.h>

namespace sound {
bool install(i2s_port_t port,bool input){
    i2s_config_t c={};
    c.mode=(i2s_mode_t)(I2S_MODE_MASTER|(input?I2S_MODE_RX:I2S_MODE_TX));
    c.sample_rate=input?16000:22050;
    c.bits_per_sample=input?I2S_BITS_PER_SAMPLE_32BIT:I2S_BITS_PER_SAMPLE_16BIT;
    c.channel_format=input?I2S_CHANNEL_FMT_ONLY_LEFT:I2S_CHANNEL_FMT_RIGHT_LEFT;
    c.communication_format=I2S_COMM_FORMAT_STAND_I2S;
    c.dma_buf_count=8;c.dma_buf_len=256;c.tx_desc_auto_clear=true;
    i2s_pin_config_t p={};
    p.mck_io_num=I2S_PIN_NO_CHANGE;p.bck_io_num=input?4:15;p.ws_io_num=input?5:16;
    p.data_out_num=input?I2S_PIN_NO_CHANGE:17;p.data_in_num=input?6:I2S_PIN_NO_CHANGE;
    return i2s_driver_install(port,&c,0,nullptr)==ESP_OK && i2s_set_pin(port,&p)==ESP_OK;
}
bool read(int16_t* out,size_t count){
    int32_t block[160];
    while(count){
        size_t got=0,n=min(count,sizeof(block)/4);
        if(i2s_read(I2S_NUM_0,block,n*4,&got,pdMS_TO_TICKS(160))!=ESP_OK||got!=n*4)return false;
        for(size_t i=0;i<n;++i)*out++=(int16_t)constrain(block[i]>>13,-32768,32767);
        count-=n;
    }
    return true;
}
bool speech(const int16_t* samples,size_t n){
    uint64_t energy=0;
    for(size_t i=0;i<n;i++)energy+=int32_t(samples[i])*samples[i];
    return energy>460u*460u*n;
}
// Clip sizes are bounded by the B1 PCM contract (10 seconds, mono, 16 kHz).
bool packet(char* json,const int16_t* samples,size_t n,bool speak){
    size_t written=0;
    strcpy(json,"{\"clip\":\"");
    if(n>160000||mbedtls_base64_encode((uint8_t*)json+9,426670,&written,
        reinterpret_cast<const uint8_t*>(samples),n*2)!=0)return false;
    strcpy(json+9+written,speak?"\",\"speak\":true}":"\",\"speak\":false}");
    return true;
}
template<class T> T number(const uint8_t* src){T v;memcpy(&v,src,sizeof(v));return v;}
template<class Check> void play(char* b64, Check valid){
    // Decode in place. The response owns the buffer until the next request.
    auto data=(uint8_t*)b64;
    size_t n=strlen(b64),length=0;
    if(mbedtls_base64_decode(data,n,&length,data,n)||length<44||
       memcmp(data,"RIFF",4)||memcmp(data+8,"WAVE",4))return;
    uint32_t rate=0;
    for(size_t pos=12;pos+8<=length;){
        auto chunk=data+pos;
        uint32_t size=number<uint32_t>(chunk+4);
        if(size>length-pos-8)return;
        if(!memcmp(chunk,"fmt ",4)&&size>=16){
            if(number<uint16_t>(chunk+8)!=1||number<uint16_t>(chunk+10)!=1||
               number<uint16_t>(chunk+22)!=16)return;
            rate=number<uint32_t>(chunk+12);
        }
        if(!memcmp(chunk,"data",4)&&rate>=8000&&rate<=48000){
            i2s_set_sample_rates(I2S_NUM_1,rate);
            for(size_t k=0;k+1<size && valid();){
                int16_t stereo[512];size_t used=0,sent=0;
                while(used<512&&k+1<size){
                    int16_t sample=number<int16_t>(chunk+8+k)/2;
                    stereo[used++]=sample;stereo[used++]=sample;k+=2;
                }
                if(i2s_write(I2S_NUM_1,stereo,used*2,&sent,pdMS_TO_TICKS(200))!=ESP_OK)break;
            }
            if(!valid())i2s_zero_dma_buffer(I2S_NUM_1);
            return;
        }
        pos+=8+size+(size&1);
    }
}
}

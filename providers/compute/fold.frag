precision highp float;
varying highp float groupId;
uniform sampler2D matrices;
uniform float n, width, reducer;
vec4 readRow(float i) {
    return floor(texture2D(matrices,vec2((i+0.5)/n,0.5))*255.+0.5);
}
// The domain has no denormals, infinities or NaNs. Normalize with exact
// powers of two. VC4 transcendental approximations lose mantissa bits.
vec4 binary32(float value) {
    if(value==0.) return vec4(0.);
    float m=abs(value)*256.;
    float e=-8.;
    if(m>=65536.) { m*=0.0000152587890625; e+=16.; }
    if(m>=256.) { m*=0.00390625; e+=8.; }
    if(m>=16.) { m*=0.0625; e+=4.; }
    if(m>=4.) { m*=0.25; e+=2.; }
    if(m>=2.) { m*=0.5; e+=1.; }
    float mant=(m-1.)*8388608.;
    float biased=e+127.;
    return vec4(mod(mant,256.),mod(floor(mant/256.),256.),
        floor(mant/65536.)+128.*mod(biased,2.),
        floor(biased/2.)+(value<0.?128.:0.))/255.;
}
void main(){
    float acc=0.;
    for(int k=0;k<32;k++){
        if(float(k)<width){
            vec2 addr=readRow(groupId*width+float(k)).ba;
            float a=(readRow(addr.x).r-128.)/16.;
            float b=(readRow(addr.y).g-128.)/16.;
            float v;
            /*MNCS*/
            if(k==0 || reducer==0.) acc+=v;
            else if(reducer==1.) acc=min(acc,v);
            else acc=max(acc,v);
        }
    }
    gl_FragColor=binary32(acc);
}

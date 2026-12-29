attribute vec2 pos;
varying highp float groupId;
void main(){
    gl_PointSize=1.;
    gl_Position=vec4(pos.x,0.,0.,1.);
    groupId=pos.y;
}

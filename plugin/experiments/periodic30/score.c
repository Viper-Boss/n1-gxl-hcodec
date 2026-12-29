#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <math.h>
#define N (1920*1080)
static uint8_t a[N],b[N];
int main(void) {
 if (fread(a,1,N,stdin)!=N || fread(b,1,N,stdin)!=N) return 2;
 double sse=0,sum=0,ea=0,eb=0;
 for(int y=0;y<1080;y+=8)for(int x=0;x<1920;x+=8){
   double u=0,v=0,p=0,q=0,r=0;
   for(int j=0;j<8;j++)for(int i=0;i<8;i++){
     int k=(y+j)*1920+x+i, m=a[k], n=b[k];
     sse+=(m-n)*(m-n);
     u+=m;v+=n;p+=m*m;q+=n*n;r+=n*m;
     if(x+i && abs(m-a[k-1])>=32){ea+=abs(m-a[k-1]); eb+=abs(n-b[k-1]);}
   }
   u/=64;v/=64;p=p/64-u*u;q=q/64-v*v;r=r/64-u*v;
   sum+=(2*u*v+6.5025)*(2*r+58.5225)/((u*u+v*v+6.5025)*(p+q+58.5225));
 }
 printf("[%.4f,%.6f,%.5f]\n",sse?10*log10(65025.*N/sse):99.,sum*64/N,ea?eb/ea:-1);
 return 0;
}

/* Graphics: Snow odds, Boom or bust, Rain odds, Temp trend, Warmest and coldest. Drawn on canvas from the page's loaded data; no outside requests.
   index.html calls wxGraphics(data, cityIndex) whenever the data or city changes. */
{
/* Google WeatherNext is internal only under Google's terms: never in an on-air graphic */
const GM=()=>D.models.filter(m=>!(D.internal||[]).includes(m));
const $=id=>document.getElementById(id);
const NAVY='#022E67',BLUE='#285DA3',ICE='#59C8FF',PALE='#D6EBFF',GRAY='#C9D2E0',WHITE='#FFFFFF';
const SIZES=[{k:'tv',w:1920,h:1080,name:'16:9 on air',file:'16x9'},{k:'feed',w:1080,h:1350,name:'4:5 feed post',file:'4x5'},{k:'story',w:1080,h:1920,name:'9:16 Story',file:'9x16'}];
const ROWS=['EURO','EURO AI','GFS','CANADIAN'];            /* rows of the approved odds layout */
const NAMES={snow:'Snow Odds',bb:'Snow Boom or Bust',rbb:'Rain Boom or Bust',wind:'Wind Gusts',rain:'Rain Odds',trend:'Temp Trend',ext:'Warmest and Coldest',ski:'NC Ski Report'};
let SKI=null,D=null,C=null,type='snow',from=0,to=14,ART=null,key='',dl=null,seq=0;
const out={},edits={};

/* ---- numbers ---- */
const sum=a=>a.reduce((s,v)=>s+(v||0),0);
const win=r=>r.slice(from,to+1);
const tots=(m,v)=>{const a=C.models[m]&&C.models[m][v+'_m'];return a&&a.length?a.map(r=>sum(win(r))):null};
const share=(a,t)=>100*a.filter(x=>x>=t-1e-9).length/a.length;
const all=v=>GM().map(m=>tots(m,v)).filter(Boolean);
/* every ensemble counts equally, whatever its member count (same as BLEND on this page) */
const blendP=(v,t)=>{const a=all(v);return a.reduce((s,x)=>s+share(x,t),0)/a.length};
function blendQ(v,q){const A=all(v),p=A.flatMap(x=>x.map(y=>[y,1/(x.length*A.length)])).sort((a,b)=>a[0]-b[0]);let c=0;for(const [y,w] of p){c+=w;if(c>=q-1e-9)return y}return p[p.length-1][0]}
const date=i=>{const [y,m,d]=D.dates[i].split('-').map(Number);return new Date(y,m-1,d)};
const MON=i=>date(i).toLocaleDateString('en-US',{month:'short'}).toUpperCase();
const md=i=>`${MON(i)} ${date(i).getDate()}`;
const span=(a,b)=>a===b?md(a):MON(a)===MON(b)?`${md(a)}–${date(b).getDate()}`:`${md(a)}–${md(b)}`;
const period=()=>from===0&&to>0?`NEXT ${to+1} DAYS`:span(from,to);
/* highest single-model chance of 0.1"+ snow each day, then the run of 5%+ days around the peak */
function bestShot(models){
  const day=D.dates.map((_,i)=>i<from||i>to?0:Math.max(0,...models.map(m=>{const a=C.models[m]&&C.models[m].snow_m;return a?share(a.map(r=>r[i]||0),.1):0})));
  let p=from;for(let i=from;i<=to;i++)if(day[i]>day[p])p=i;
  if(day[p]<5)return `NOTHING SHOWING THROUGH ${md(to)}`;
  let a=p,b=p;while(a>from&&day[a-1]>=5)a--;while(b<to&&day[b+1]>=5)b++;return 'BEST SHOT: '+span(a,b);
}
const amt=v=>v<.1?'0"':v<.75?'<1"':v<2?(Math.round(v*2)/2)+'"':Math.round(v)+'"';
const oddsRows=(v,ths)=>ROWS.filter(m=>tots(m,v)).map(m=>({name:m,vals:ths.map(t=>Math.round(share(tots(m,v),t)))}));
const pick=(sets,ladder,v,cut)=>{const ms=ROWS.filter(m=>tots(m,v));let top=ladder[0];ladder.forEach(t=>{if(ms.some(m=>share(tots(m,v),t)>=cut))top=t});return sets.find(s=>s[s.length-1]>=top)||sets[sets.length-1]};
const lab=t=>(t<1?String(t).replace(/^0/,''):t)+'"+';

/* wettest day of the window: blend mean rain, with the blend's chance of 0.1"+ that day */
function wettest(){
  const ms=GM().filter(m=>C.models[m]&&C.models[m].rain_m);let w=from,best=-1,pr=0;
  for(let i=from;i<=to;i++){const x=ms.reduce((t,m)=>{const r=C.models[m].rain_m;return t+sum(r.map(z=>z[i]))/r.length},0)/ms.length;if(x>best){best=x;w=i;pr=ms.reduce((t,m)=>t+share(C.models[m].rain_m.map(z=>z[i]||0),.1),0)/ms.length}}
  return best<.02?`MAINLY DRY THROUGH ${md(to)}`:`WETTEST DAY: ${date(w).toLocaleDateString('en-US',{weekday:'short'}).toUpperCase()} ${md(w)} • ${Math.round(pr)}% CHANCE OF RAIN`;
}
const ramt=v=>v<.05?'0"':v<1?(Math.round(v*20)/20).toFixed(2).replace(/^0/,'')+'"':(Math.round(v*4)/4)+'"';
/* wind: peak gust over the window from each wind ensemble (Euro and GFS); blend counts them equally */
const WMS=()=>(D.wind_models||[]).filter(m=>C.wind&&C.wind[m]&&!(D.internal||[]).includes(m));
/* a run that ends a few hours early still counts, so the Euro's last half-day doesn't drop it */
const wpk=m=>{const n=(to-from+1)*4,a=C.wind[m].map(r=>r.slice(from*4,(to+1)*4).filter(v=>v!=null));return a.some(r=>r.length<n-4||!r.length)?null:a.map(r=>Math.max(...r))};
const WPART=['OVERNIGHT','MORNING','AFTERNOON','EVENING'];
function windContent(sub){
  const ms=WMS().filter(m=>wpk(m));if(!ms.length)return {rows:[],none:'This refresh has no wind gust data. It comes with the next refresh.'};
  const L=ms.map(wpk),bl=t=>L.reduce((s,v)=>s+share(v,t),0)/L.length;
  const lad=[20,30,40,46,58,70];let top=lad[0];lad.forEach(t=>{if(L.some(v=>share(v,t)>=5))top=t});
  const s=[[20,30,40,46],[30,40,46,58],[40,46,58,70]].find(x=>x[3]>=top)||[40,46,58,70];
  const rows=[{name:'BLEND',vals:s.map(t=>Math.round(bl(t)))},...ms.map((m,i)=>({name:m,vals:s.map(t=>Math.round(share(L[i],t)))}))];
  const P=L.flatMap(v=>v.map(y=>[y,1/(v.length*L.length)])).sort((a,b)=>a[0]-b[0]),Q=q=>{let c=0;for(const [y,w] of P){c+=w;if(c>=q-1e-9)return y}return P[P.length-1][0]};
  const r5=v=>Math.round(v/5)*5,a=r5(Q(.25)),b=r5(Q(.75));
  let wk=from*4,wv=-1;for(let k=from*4;k<(to+1)*4;k++){const v=ms.map(m=>C.wind[m].map(r=>r[k]).filter(x=>x!=null)).filter(v=>v.length);if(!v.length)continue;
    const mid=v.reduce((t,x)=>t+[...x].sort((p,q)=>p-q)[x.length>>1],0)/v.length;if(mid>wv){wv=mid;wk=k}}
  const adv=Math.round(bl(46)),last=s.indexOf(46);
  return {title:'WIND GUSTS',sub,kind:'table',cols:s.map(t=>t+'+ MPH'),rows,hi:last>=0&&adv>0?[0,last]:null,
    l1:a===b?`PEAK GUSTS AROUND ${b} MPH`:`PEAK GUSTS MOST LIKELY ${a}–${b} MPH`,
    l2:`WINDIEST: ${DN(wk>>2)} ${md(wk>>2)} ${WPART[wk%4]}`+(adv>=5?` • ${adv}% CHANCE OF 46+ MPH`:'')};
}
/* daily highs and lows: each ensemble's mean averaged equally, only where at least 3 ensembles reach that day */
function temps(){
  const T=[],nr=(C.climo&&C.climo.normals)||[];
  for(let i=from;i<=to;i++){const q={i,n:nr.find(x=>x.date===D.dates[i])};
    for(const k of ['hi','lo']){const a=GM().map(m=>((C.models[m]&&C.models[m][k+'_m'])||[]).map(z=>z[i]).filter(v=>v!=null)).filter(v=>v.length);
      if(a.length<3)return T;q[k]=a.reduce((t,v)=>t+sum(v)/v.length,0)/a.length;
      const p=a.flatMap(v=>v.map(y=>[y,1/(v.length*a.length)])).sort((x,y)=>x[0]-y[0]),Q=z=>{let c=0;for(const [y,w] of p){c+=w;if(c>=z-1e-9)return y}return p[p.length-1][0]};q[k+'b']=[Q(.1),Q(.9)]}
    T.push(q)}
  return T;
}
function shape(H){
  const n=H.length;if(n<2)return 'TEMPERATURE OUTLOOK';if(Math.max(...H)-Math.min(...H)<8)return 'STEADY TEMPERATURES';
  const turn=V=>{const p=V.indexOf(Math.max(...V));return Math.min(V[p]-Math.min(...V.slice(0,p+1)),V[p]-Math.min(...V.slice(p)))},up=turn(H),dn=turn(H.map(v=>-v));
  if(Math.max(up,dn)>=7)return up>=dn?'WARMING UP, THEN COLDER':'COLDER, THEN WARMING UP';
  const t=Math.max(1,Math.floor(n/3)),d=(sum(H.slice(-t))-sum(H.slice(0,t)))/t;return d>=4?'WARMING TREND':d<=-4?'COOLING TREND':'UPS AND DOWNS';
}
const DN=i=>date(i).toLocaleDateString('en-US',{weekday:'short'}).toUpperCase();
function tempContent(){
  const T=temps();if(!T.length)return {rows:[],none:'This refresh has no ensemble temperatures for those dates.'};
  const R=Math.round,end=T[T.length-1].i,per=from===0&&end>0?`NEXT ${end+1} DAYS`:span(from,end),sub=`${C.name.toUpperCase()} • ${per}`;
  const top=(k,s)=>T.reduce((a,b)=>s*b[k]>s*a[k]?b:a),w=top('hi',1),c=top('hi',-1),l=top('lo',-1);
  if(type==='trend')return {title:'TEMP TREND',sub,kind:'trend',T,rows:T,l1:shape(T.map(t=>t.hi)),
    l2:T.length<2?`HIGH ${R(w.hi)}° • LOW ${R(l.lo)}°`:`WARMEST: ${md(w.i)} (${R(w.hi)}°) • COOLEST: ${md(c.i)} (${R(c.hi)}°)`};
  const N=T.filter(t=>t.n&&t.n.hi!=null&&t.n.lo!=null),av=f=>sum(N.map(f))/N.length,a=N.length?R(av(t=>(t.hi+t.lo-t.n.hi-t.n.lo)/2)):null,fz=T.filter(t=>R(t.lo)<=32).length;
  return {title:'WARMEST & COLDEST',sub,kind:'bb',cards:[{t:'WARMEST DAY',v:R(w.hi)+'°',c:`${DN(w.i)} ${md(w.i)}`},{t:'COLDEST LOW',v:R(l.lo)+'°',c:`${DN(l.i)} ${md(l.i)}`,hi:1},
      {t:'DAYS AT FREEZING',v:String(fz),c:`OF ${T.length} WITH A LOW OF 32° OR COLDER`}],
    l1:a==null?'TEMPERATURE OUTLOOK':Math.abs(a)<2?'CLOSE TO NORMAL OVERALL':`ABOUT ${Math.abs(a)}° ${a>0?'WARMER':'COLDER'} THAN NORMAL OVERALL`,
    l2:N.length?`NORMAL HIGH ${R(av(t=>t.n.hi))}° • NORMAL LOW ${R(av(t=>t.n.lo))}°`:''};
}

/* ski report: numbers come from ski.json, which the daily ski run replaces */
function skiContent(){
  if(!SKI||!Array.isArray(SKI.rows)||!SKI.rows.length)return {rows:[],none:'The ski report has not loaded. Try reloading the page.'};
  const [y,m,d]=SKI.date.split('-').map(Number);
  return {title:'NC SKI REPORT',sub:new Date(y,m-1,d).toLocaleDateString('en-US',{weekday:'long',month:'long',day:'numeric'}).toUpperCase(),kind:'ski',rows:SKI.rows,note:SKI.note||'',
    l1:SKI.rows.map(r=>r.open?`${r.name} ${r.trails} of ${r.total} trails open, base ${r.base}, new snow ${r.snow}`:`${r.name} ${r.status}, ${r.line}`).join('. '),l2:SKI.note||''};
}
function content(){
  if(type==='ski')return skiContent();
  if(type==='trend'||type==='ext')return tempContent();
  const city=C.name.toUpperCase(),sub=`${city} • ${period()}`;
  if(type==='snow'){
    const s=pick([[1,2,3],[1,3,6],[2,4,8],[3,6,12],[4,8,12],[6,12,18],[6,12,24]],[1,2,3,4,6,8,12,18,24],'snow',5);
    const rows=oddsRows('snow',[.1,...s]),mx=Math.max(0,...rows.map(r=>r.vals[0]));
    return {title:'SNOW ODDS',sub,kind:'table',cols:['ANY SNOW',...s.map(lab)],rows,hi:mx>0?[rows.findIndex(r=>r.vals[0]===mx),0]:null,
      l1:mx===0?'NO SNOW IN SIGHT':mx<20?'LOW ODDS FOR SNOW':mx<50?'SNOW CHANCES TO WATCH':mx<80?'SNOW LOOKS POSSIBLE':'SNOW LOOKS LIKELY',l2:bestShot(ROWS)};
  }
  if(type==='wind')return windContent(sub);
  if(type==='rbb'){
    const lo=blendQ('rain',.1),mid=blendQ('rain',.5),hi=blendQ('rain',.9),q=x=>Math.round(blendQ('rain',x)*4)/4,a=q(.25),b=q(.75),one=Math.round(blendP('rain',1));
    return {title:'BOOM OR BUST?',sub:`RAIN • ${sub}`,kind:'bb',cards:[
      {t:'BUST',v:ramt(lo),c:lo<.05?'1 IN 10 MODEL RUNS SHOW LITTLE OR NONE':'1 IN 10 CHANCE OF LESS'},
      {t:'MOST LIKELY',v:ramt(mid),c:'MIDDLE OF ALL MODEL RUNS',hi:1},
      {t:'BOOM',v:ramt(hi),c:'1 IN 10 CHANCE OF MORE'}],
      l1:b<.25?'LITTLE OR NO RAIN LIKELY':one>=10?`${one}% CHANCE OF 1" OR MORE`:a===b?`MOST LIKELY AROUND ${b}"`:`MOST LIKELY ${a}–${b}"`,l2:wettest()};
  }
  if(type==='rain'){
    const s=pick([[.1,.25,.5,1],[.25,.5,1,2],[.5,1,2,3],[1,2,3,4],[1,2,4,6],[2,4,6,8]],[1,2,3,4,6,8],'rain',10),rows=oddsRows('rain',s);
    const q=x=>Math.round(blendQ('rain',x)*4)/4,a=q(.25),b=q(.75),last=s.length-1,mx=Math.max(0,...rows.map(r=>r.vals[last]));
    const dry=b<.25;
    return {title:'RAIN ODDS',sub,kind:'table',cols:s.map(lab),rows,hi:mx>0?[rows.findIndex(r=>r.vals[last]===mx),last]:null,
      l1:dry?'LITTLE OR NO RAIN LIKELY':a===b?`MOST LIKELY AROUND ${b}"`:a===0?`MOST LIKELY UP TO ${b}"`:`MOST LIKELY ${a}–${b}"`,
      l2:wettest()};
  }
  const lo=blendQ('snow',.1),mid=blendQ('snow',.5),hi=blendQ('snow',.9),any=Math.round(blendP('snow',.1)),none=100-any,one=Math.round(blendP('snow',1));
  return {title:'BOOM OR BUST?',sub:`SNOW • ${sub}`,kind:'bb',cards:[
      {t:'BUST',v:amt(lo),c:lo<.1?`${none}% OF MODEL RUNS SHOW NO MEASURABLE SNOW`:'1 IN 10 CHANCE OF LESS'},
      {t:'MOST LIKELY',v:amt(mid),c:mid<.1?'MOST MODEL RUNS SHOW NO MEASURABLE SNOW':'MIDDLE OF ALL MODEL RUNS',hi:1},
      {t:'BOOM',v:amt(hi),c:hi<.1?'9 IN 10 MODEL RUNS SHOW NONE':hi<.75?(one?`${one}% CHANCE OF 1" OR MORE`:'NO MODEL RUNS REACH 1"'):'1 IN 10 CHANCE OF MORE'}],
    l1:any===0?'NO SNOW IN SIGHT':`${any}% CHANCE OF MEASURABLE SNOW`,l2:bestShot(GM())};
}

/* ---- drawing ---- */
const font=(c,w,s)=>c.font=`${w} ${s}px WIPN`;
/* text centred on its capital height; shrinks to fit maxW */
function txt(c,s,x,cy,size,w,col,al='center',maxW=1e9){
  font(c,w,size);const m=c.measureText(s).width;if(m>maxW){size*=maxW/m;font(c,w,size)}
  c.fillStyle=col;c.textAlign=al;c.textBaseline='alphabetic';c.fillText(s,x,cy+size*.35);
}
function pct(c,n,x,cy,size){const t=String(n),s2=size*.58;font(c,800,size);const a=c.measureText(t).width;font(c,800,s2);const b=c.measureText('%').width;
  c.fillStyle=NAVY;c.textAlign='left';font(c,800,size);c.fillText(t,x-(a+b)/2,cy+size*.35);font(c,800,s2);c.fillText('%',x-(a+b)/2+a,cy+size*.35)}
function wrap(c,s,maxW){const L=[];let cur='';for(const w of s.split(' ')){const n=cur?cur+' '+w:w;if(cur&&c.measureText(n).width>maxW){L.push(cur);cur=w}else cur=n}L.push(cur);return L}
const box=(c,x,y,w,h,f)=>{c.fillStyle=f;c.fillRect(x,y,w,h)};
const img=(c,im,x,y,h)=>{const w=im.width*h/im.height;c.drawImage(im,x,y,w,h);return w};

function header(c,S,G){
  if(S.k==='story'){const x=54,y=250,w=972,h=290;box(c,x,y,w,h,WHITE);
    const a=ART.wfmy.width*104/ART.wfmy.height,b=ART.wi.width*100/ART.wi.height,x0=x+(w-a-b-32)/2;img(c,ART.wfmy,x0,y+22,104);img(c,ART.wi,x0+a+32,y+24,100);
    txt(c,G.title,540,y+180,86,800,NAVY,'center',w-60);txt(c,G.sub,540,y+250,44,600,NAVY,'center',w-60);return}
  const tv=S.k==='tv',x=tv?84:54,y=tv?34:54,w=tv?1752:972,h=tv?140:160,p=tv?36:24,g=tv?28:18,lh=tv?112:100;
  box(c,x,y,w,h,WHITE);let cx=x+p;cx+=img(c,ART.wfmy,cx,y+(h-lh)/2,lh)+g;cx+=img(c,ART.wi,cx,y+(h-(tv?108:84))/2,tv?108:84)+g;
  const r=x+w-p-(tv?120:0),m=(cx+r)/2;txt(c,G.title,m,y+(tv?44:58),tv?80:76,800,NAVY,'center',r-cx);txt(c,G.sub,m,y+(tv?111:115),tv?46:36,600,NAVY,'center',r-cx);
}
function table(c,S,G,x,y,w,h){
  const tv=S.k==='tv',px=tv?40:24,c0=tv?440:270,n=G.rows.length,hd=tv?64:78,pad=tv?27:20,cw=(w-2*px-c0)/4,rh=(h-2*pad-hd-4)/Math.max(n,1);
  box(c,x,y,w,h,WHITE);
  G.cols.forEach((t,i)=>{const X=x+px+c0+cw*(i+.5);if(!tv&&t.endsWith(' MPH')){txt(c,t.slice(0,-4),X,y+pad+hd*.36,40,800,BLUE,'center',cw-10);txt(c,'MPH',X,y+pad+hd*.82,26,800,BLUE,'center',cw-10)}else txt(c,t,X,y+pad+hd*.5,tv?40:36,800,BLUE,'center',cw-10)});
  G.rows.forEach((r,j)=>{const ry=y+pad+hd+j*rh;
    if(G.hi&&G.hi[0]===j)box(c,x+px+c0+cw*G.hi[1],ry,cw,rh,PALE);
    box(c,x+px,ry,w-2*px,4,GRAY);txt(c,r.name,x+px+(tv?20:4),ry+rh/2+2,tv?54:46,800,NAVY,'left',c0-(tv?30:14));
    r.vals.forEach((v,i)=>pct(c,v,x+px+c0+cw*(i+.5),ry+rh/2+2,tv?72:62))});
  box(c,x+px,y+h-pad-4,w-2*px,4,GRAY);
}
function bb(c,S,G,x,y,w,h){
  const tv=S.k==='tv',g=tv?26:20;
  G.cards.forEach((k,i)=>{
    if(tv){const cw=(w-2*g)/3,cx=x+i*(cw+g),m=cx+cw/2;box(c,cx,y,cw,h,k.hi?PALE:WHITE);box(c,cx,y,cw,86,k.hi?NAVY:BLUE);txt(c,k.t,m,y+43,50,800,WHITE,'center',cw-40);
      txt(c,k.v,m,y+226,190,800,NAVY,'center',cw-40);font(c,600,36);const L=wrap(c,k.c,cw-70);L.forEach((l,j)=>txt(c,l,m,y+(L.length>1?388:408)+j*46,36,600,NAVY));return}
    const ch=(h-2*g)/3,cy=y+i*(ch+g),lw=w*.52;box(c,x,cy,w,ch,k.hi?PALE:WHITE);box(c,x,cy,18,ch,k.hi?NAVY:BLUE);
    font(c,600,36);const L=wrap(c,k.c,lw-70),top=cy+ch/2-(58+L.length*44)/2;
    txt(c,k.t,x+54,top+26,60,800,NAVY,'left',lw-60);L.forEach((l,j)=>txt(c,l,x+54,top+88+j*44,36,600,NAVY,'left'));
    txt(c,k.v,x+lw+(w-lw)/2,cy+ch/2,170,800,NAVY,'center',w-lw-40)});
}
const RED='#D3202A',NORM='#7A889E';
function trend(c,S,G,x,y,w,h){
  const tv=S.k==='tv',T=G.T,n=T.length,px=tv?34:20,cw=(w-2*px)/n,X=k=>x+px+cw*(k+.5),lg=tv?62:70,ft=tv?84:92,fs=Math.min(tv?44:42,cw*.5);
  box(c,x,y,w,h,WHITE);
  const v=T.flatMap(t=>[...t.hib,...t.lob,t.hi,t.lo,...(t.n?[t.n.hi,t.n.lo]:[])]).filter(z=>z!=null),y0=Math.min(...v),y1=Math.max(...v,y0+10),a=y+lg+fs*.9,b=y+h-ft-fs*.9,Y=z=>b-(b-a)*(z-y0)/(y1-y0);
  for(let k=0;k<n;k++)if(k%2)box(c,x+px+cw*k,y+lg,cw,h-lg-12,'#F1F5FA');
  const path=(f,col,wd,dash)=>{c.beginPath();let pen=0;T.forEach((t,k)=>{const z=f(t);if(z==null){pen=0;return}pen?c.lineTo(X(k),Y(z)):c.moveTo(X(k),Y(z));pen=1});c.strokeStyle=col;c.lineWidth=wd;c.lineJoin='round';c.setLineDash(dash||[]);c.stroke();c.setLineDash([])};
  for(const [k,col] of [['hib','rgba(211,32,42,.16)'],['lob','rgba(40,93,163,.18)']]){c.beginPath();T.forEach((t,i)=>c[i?'lineTo':'moveTo'](X(i),Y(t[k][1])));for(let i=n-1;i>=0;i--)c.lineTo(X(i),Y(T[i][k][0]));c.closePath();c.fillStyle=col;c.fill()}
  const hasN=T.some(t=>t.n);if(hasN){path(t=>t.n&&t.n.hi,NORM,4,[12,10]);path(t=>t.n&&t.n.lo,NORM,4,[12,10])}
  path(t=>t.hi,RED,8);path(t=>t.lo,BLUE,8);
  const halo=(s,X0,cy,col)=>{font(c,800,fs);c.textAlign='center';c.textBaseline='alphabetic';c.strokeStyle=WHITE;c.lineWidth=fs*.22;c.lineJoin='round';c.strokeText(s,X0,cy+fs*.35);c.fillStyle=col;c.fillText(s,X0,cy+fs*.35)};
  T.forEach((t,k)=>{for(const [z,col] of [[t.hi,RED],[t.lo,BLUE]]){c.beginPath();c.arc(X(k),Y(z),tv?10:9,0,7);c.fillStyle=col;c.fill()}
    halo(String(Math.round(t.hi)),X(k),Y(t.hi)-fs*.78,RED);halo(String(Math.round(t.lo)),X(k),Y(t.lo)+fs*.78,BLUE);
    txt(c,cw<90?DN(t.i)[0]:DN(t.i),X(k),y+h-ft+16,tv?32:32,800,NAVY,'center',cw-8);txt(c,String(date(t.i).getDate()),X(k),y+h-ft+54,tv?30:32,600,BLUE,'center',cw-8)});
  let lx=x+px+10;const ly=y+lg/2,ls=tv?32:30;for(const [s,col,d] of [['HIGHS',RED],['LOWS',BLUE],...(hasN?[['NORMAL',NORM,1]]:[])]){c.beginPath();c.moveTo(lx,ly);c.lineTo(lx+52,ly);c.strokeStyle=col;c.lineWidth=d?5:8;c.setLineDash(d?[12,8]:[]);c.stroke();c.setLineDash([]);txt(c,s,lx+64,ly,ls,800,d?'#5A6880':col,'left');lx+=64+c.measureText(s).width+44}
}
function ski(c,S,G){
  const tv=S.k==='tv',L=tv?{x:728,w:1108,y:194,t:238,b:806,f:838}:S.k==='feed'?{x:54,w:972,y:716,t:756,b:1236,f:1272}:{x:54,w:972,y:1048,t:1090,b:1546,f:1578};
  const W=tv?[424,232,212,204]:[352,216,200,168],g=12,n=G.rows.length,rh=(L.b-L.t-g*(n-1))/n,xs=W.map((_,i)=>L.x+sum(W.slice(0,i))+g*i);
  ['TRAILS OPEN','BASE DEPTH','NEW SNOW'].forEach((t,i)=>txt(c,t,xs[i+1]+W[i+1]/2,L.y+18,30,800,WHITE,'center',W[i+1]-4));
  G.rows.forEach((r,j)=>{const y=L.t+j*(rh+g),m=y+rh/2;box(c,xs[0],y,W[0],rh,WHITE);
    if(tv)txt(c,r.name,xs[0]+26,m,41,800,NAVY,'left',W[0]-44);
    else{font(c,800,42);const ls=wrap(c,r.name,W[0]-44);ls.forEach((l,i)=>txt(c,l,xs[0]+22,m+(i-(ls.length-1)/2)*44,42,800,NAVY,'left',W[0]-40))}
    if(!r.open){const x=xs[1],w=L.x+L.w-x;box(c,x,y,w,rh,PALE);txt(c,r.status,x+28,m-24,34,600,NAVY,'left',w-50);txt(c,r.line,x+28,m+23,tv?40:42,800,NAVY,'left',w-50);return}
    [`${r.trails} OF ${r.total}`,r.base,r.snow].forEach((v,i)=>{const x=xs[i+1],w=W[i+1];box(c,x,y,w,rh,NAVY);c.strokeStyle='#5BA4E6';c.lineWidth=4;c.strokeRect(x+2,y+2,w-4,rh-4);
      txt(c,v,x+w/2,m,[50,46,56][i],800,WHITE,'center',w-32)})});
  if(G.note)txt(c,G.note,L.x,L.f,28,600,WHITE,'left');txt(c,'VIA RESORT SNOW REPORTS',L.x+L.w,L.f,28,600,WHITE,'right');
}
/* photo behind the banner: [source x,y,w,h as shares of the picture] -> [x,y,w,h] on the graphic */
const SKIPIC={tv:[[.1145,0,.437,1],[0,0,708,1080]],feed:[[0,.083,1,.7917],[0,130,1080,570]],story:[[0,.054,1,.8194],[0,440,1080,590]]};
function skiPhoto(c,S){const p=ART.ski;if(!p)return;const [[a,b,w,h],d]=SKIPIC[S.k];c.drawImage(p,a*p.width,b*p.height,w*p.width,h*p.height,...d);
  /* small see-through photo credit */
  const s='PHOTO COURTESY BEECH MOUNTAIN',tv=S.k==='tv';c.save();c.globalAlpha=tv?.6:.75;txt(c,s,tv?84:S.w-54,tv?194:d[1]+d[3]-33,18,600,WHITE,tv?'left':'right');c.restore()}
function bar(c,S,G,x,y,w,h){
  const tv=S.k==='tv';box(c,x,y,w,h,NAVY);c.strokeStyle=ICE;c.lineWidth=6;c.strokeRect(x+3,y+3,w-6,h-6);
  const one=!G.l2;txt(c,G.l1,x+w/2,y+h*(one?.5:.35),tv?52:56,800,WHITE,'center',w-60);if(!one)txt(c,G.l2,x+w/2,y+h*.74,tv?34:38,600,PALE,'center',w-60);
}
function draw(S,G){
  const cv=document.createElement('canvas');cv.width=S.w;cv.height=S.h;const c=cv.getContext('2d');
  const k=Math.max(S.w/ART.bg.width,S.h/ART.bg.height),bw=ART.bg.width*k,bh=ART.bg.height*k;box(c,0,0,S.w,S.h,NAVY);c.drawImage(ART.bg,(S.w-bw)/2,(S.h-bh)/2,bw,bh);
  if(G.kind==='ski')skiPhoto(c,S);header(c,S,G);if(G.kind==='ski'){ski(c,S,G);return cv}const mid=G.kind==='bb'?bb:G.kind==='trend'?trend:table;
  if(S.k==='tv'){mid(c,S,G,84,204,1752,506);bar(c,S,G,84,734,1752,112)}
  else if(S.k==='feed'){mid(c,S,G,54,240,972,780);bar(c,S,G,54,1046,972,170)}
  else{mid(c,S,G,54,566,972,760);bar(c,S,G,54,1352,972,170)}
  if(S.k!=='tv')txt(c,`MODEL DATA UPDATED ${String(D.updated).toUpperCase()}`,540,S.k==='feed'?1265:1566,28,600,WHITE,'center',972);
  return cv;
}

/* ---- page ---- */
async function art(){
  if(ART)return ART;const bm=u=>fetch(u).then(r=>{if(!r.ok)throw new Error(u);return r.blob()}).then(b=>createImageBitmap(b));
  const [bg,wfmy,wi]=await Promise.all([bm('bg.jpg'),bm('wfmy.webp'),bm('wi.webp'),document.fonts.load('800 40px WIPN'),document.fonts.load('600 40px WIPN')]);
  return ART={bg,wfmy,wi};
}
/* toBlob can wait seconds for an idle moment, leaving the last graphic on screen; this is immediate */
const png=cv=>{const s=atob(cv.toDataURL('image/png').split(',')[1]),a=new Uint8Array(s.length);for(let i=0;i<s.length;i++)a[i]=s.charCodeAt(i);return new Blob([a],{type:'image/png'})};
const fname=S=>type==='ski'?`NC Ski Report ${SKI.date} ${S.file}.png`:`${C.name} ${NAMES[type]} ${span(from,to).replace('–','-')} ${S.file}.png`.replace(/[^A-Za-z0-9 ._-]/g,'');
async function paint(){
  if(!D||!C)return;const my=++seq;
  try{
    await art();if(my!==seq)return;
    if(type==='ski'&&!ART.ski){ART.ski=await fetch('ski-photo.jpg').then(r=>r.blob()).then(b=>createImageBitmap(b));if(my!==seq)return}
    const G=content(),e=edits[type]||{};$('gL1').placeholder=G.l1;$('gL2').placeholder=G.l2;
    if(e.l1)G.l1=e.l1.toUpperCase();if(e.l2)G.l2=e.l2.toUpperCase();
    if(!G.cards&&!G.rows.length){$('gMsg').textContent=G.none||'The models for this graphic are missing from this refresh.';for(const S of SIZES){$('g_'+S.k).removeAttribute('src');delete out[S.k]}return}
    for(const S of SIZES){const b=png(draw(S,G));
      const o=out[S.k]||(out[S.k]={});if(o.url)URL.revokeObjectURL(o.url);o.blob=b;o.name=fname(S);o.url=URL.createObjectURL(b);
      const im=$('g_'+S.k);im.src=o.url;im.alt=`${G.title} ${G.sub}. ${G.l1}. ${G.l2}`}
    $('gMsg').textContent=type==='ski'?`Resort pages last checked ${SKI.checked}.`:'';
  }catch(err){$('gMsg').textContent='The graphics could not draw. Try reloading the page.';console.error(err)}
}
function dayMenus(){
  const o=D.dates.map((_,i)=>`<option value="${i}">${date(i).toLocaleDateString('en-US',{weekday:'short',month:'short',day:'numeric'})}</option>`).join('');
  $('gFrom').innerHTML=o;$('gTo').innerHTML=o;$('gFrom').value=from;$('gTo').value=to;
}
window.wxGraphics=(d,i)=>{const k=d.dates.join();D=d;C=d.cities[i];if(k!==key){key=k;from=0;to=d.dates.length-1;dayMenus()}paint()};
$('gFigs').innerHTML=SIZES.map(S=>`<figure class="g-${S.k}"><img id="g_${S.k}" width="${S.w}" height="${S.h}" alt=""><figcaption><span>${S.name} <span class="dim">${S.w}×${S.h}</span></span><span class="gbtns"><button type="button" data-c="${S.k}">Copy</button><button type="button" data-s="${S.k}" hidden>Save PNG</button></span></figcaption></figure>`).join('');
$('gTabs').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;type=b.dataset.v;document.querySelector('#graphics .gctl').style.display=type==='ski'?'none':'';$('gTabs').querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b));
  const ed=edits[type]||{};$('gL1').value=ed.l1||'';$('gL2').value=ed.l2||'';$('gMsg').textContent='';paint()});
$('gFrom').addEventListener('change',e=>{from=+e.target.value;if(to<from){to=from;$('gTo').value=to}paint()});
$('gTo').addEventListener('change',e=>{to=+e.target.value;if(from>to){from=to;$('gFrom').value=from}paint()});
for(const [id,k] of [['gL1','l1'],['gL2','l2']])$(id).addEventListener('input',e=>{(edits[type]=edits[type]||{})[k]=e.target.value.trim();paint()});
/* the page runs inside Claude's frame, where some browsers refuse a copy or never answer: give up after 4 seconds */
async function copy(b){
  const o=out[b.dataset.c];if(!o||!o.blob){$('gMsg').textContent='There is no graphic to copy for this view.';return}
  clearTimeout(b.t);b.disabled=true;b.textContent='Copying…';let ok=false;
  try{if(!navigator.clipboard?.write||typeof ClipboardItem==='undefined')throw new Error('unsupported');
    await Promise.race([navigator.clipboard.write([new ClipboardItem({'image/png':o.blob})]),new Promise((_,no)=>setTimeout(()=>no(new Error('no answer')),4000))]);ok=true}catch(x){}
  b.disabled=false;b.textContent=ok?'Copied':'Not copied';b.t=setTimeout(()=>{b.textContent='Copy'},2500);
  $('gMsg').textContent=ok?'Graphic copied. Paste it into an email, text or document.':'This browser blocked the copy. Right-click the picture and choose Copy image, or press and hold it on a phone.';
}
$('gFigs').addEventListener('click',async e=>{const b=e.target.closest('button');if(!b)return;if(b.dataset.c)return copy(b);if(!dl)return;const o=out[b.dataset.s];if(!o||!o.blob)return;
  try{await dl.save({filename:o.name,data:o.blob});$('gMsg').textContent='Saved '+o.name}catch(x){$('gMsg').textContent='Not saved. You can also right-click the picture, or press and hold it on a phone, to save it.'}});
(async()=>{try{if(!window.claude||!claude.use)return;dl=await claude.use('downloads');if(dl)$('gFigs').querySelectorAll('[data-s]').forEach(b=>b.hidden=false)}catch(e){}})();
}

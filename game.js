const byId=id=>document.getElementById(id);
const board=byId('board'), start=byId('play'), pause=byId('pause'), statusLine=byId('feedback');
const options=[...board.querySelectorAll('button')];
const rounds=[
  [['widget-1.txt','10','ca48','0644'],['widget-1.txt','10','c22b','0644']],
  [['widget-2.txt','10','ca48','0644'],['widget-old.txt','10','ca48','0644']],
  [['widget-3.txt','10','ca48','0644'],['widget-3.txt','10','ca48','0644']],
  [['widget-4.txt','10','ca48','0644'],['widget-4.txt','10','ca48','0755']],
  [['widget-5.txt','10','ca48','0644'],['widget-5.txt','11','ca48','0644']]
];
const ar=document.documentElement.lang==='ar';
const say=(en,arabic)=>ar?arabic:en;
let index=0,score=0,left=75000,last=0,timer,playing=false,paused=false;
const clock=()=>{byId('time').textContent=Math.ceil(left/1000)};
function stop(){
  if(timer)left=Math.max(0,left-performance.now()+last);
  clearInterval(timer);timer=null;clock();
}
function finish(timeout){
  stop();playing=false;
  board.inert=true;pause.hidden=true;start.hidden=false;
  start.textContent=say("Replay","العب مجددًا");
  const result=score>=4?say("Comparison complete","اكتملت المقارنة"):say("Try again","حاول مجددًا");
  statusLine.textContent=[timeout?say("Time up","انتهى الوقت"):statusLine.textContent,result,score+"/5",say("Unresolved ","لم تُحسم ")+(5-index)].join(" · ");
  start.focus({preventScroll:true});
}
function resume(){
  if(!playing||paused||document.hidden||timer)return;
  last=performance.now();
  timer=setInterval(()=>{
    const remaining=left-performance.now()+last;
    byId('time').textContent=Math.max(0,Math.ceil(remaining/1000));
    if(remaining<=0)finish(true);
  },120);
}
function show(){
  byId("progress").textContent=(index+1)+" / 5";
  const pair=rounds[index];
  pair.forEach((side,j)=>side.forEach((value,i)=>byId("value-"+j+"-"+i).textContent=value));
  // Each practice digest has four hex characters. Show its 16 bits above or below the seam.
  const bits=pair.map(side=>parseInt(side[2],16).toString(2).padStart(16,'0'));
  const bars=byId('bars');
  bars.replaceChildren();
  for(let i=0;i<16;i++){
    const bar=document.createElement('span');
    bar.className=(bits[0][i]==='1'?'up ':'')+(bits[1][i]==='1'?'down ':'')+(bits[0][i]!==bits[1][i]?'delta':'');
    bars.append(bar);
  }
}
function answer(choice){
  if(!playing||!timer||paused)return;
  if(performance.now()-last>=left)return finish(true);
  const [a,b]=rounds[index];
  const correct=a.findIndex((v,i)=>v!==b[i]);
  const ok=choice===correct;
  if(ok)score++;
  byId('score').textContent=score;
  byId('marks').children[index].className=ok?'right':'wrong';
  statusLine.textContent=(ok?say('Correct','إجابة صحيحة'):say('Incorrect','إجابة غير صحيحة'))+' · '+options[correct<0?4:correct].querySelector('span').textContent;
  if(++index===rounds.length)finish(false);else show();
}
start.onclick=()=>{
  index=score=0;left=75000;paused=false;playing=true;
  for(const m of byId('marks').children)m.className='';
  byId('score').textContent='0';
  statusLine.textContent='';
  start.hidden=true;pause.hidden=false;board.inert=false;
  pause.textContent=say('Pause','إيقاف مؤقت');
  show();clock();resume();options[0].focus({preventScroll:true});
};
pause.onclick=()=>{
  paused=!paused;board.inert=paused;board.classList.toggle('paused',paused);
  pause.textContent=paused?say("Resume","متابعة"):say("Pause","إيقاف مؤقت");
  if(paused)stop();else resume();
};
options.forEach((btn,i)=>btn.onclick=()=>answer(i===4?-1:i));
document.addEventListener('keydown',event=>{
  if(event.altKey||event.ctrlKey||event.metaKey||event.repeat)return;
  if(/^[1-5]$/.test(event.key))answer(event.key==='5'?-1:Number(event.key)-1);
});
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();else resume()});
new IntersectionObserver(([entry])=>byId('bars').classList.toggle('still',!entry.isIntersecting)).observe(byId('bars'));
show();start.hidden=false;
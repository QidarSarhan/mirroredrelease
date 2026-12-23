// Demo data includes a final LF, just like the files in assets/demo.
const arabic = L === "ar";
const local = (en, ar) => arabic ? ar : en;
const file = (value, mode=420) => {
  const bytes = enc.encode(value+"\n");
  return {size:bytes.length, hash:hex(sha(bytes)), mode};
};
const original = file("widget-v1");
const drift = file("widget-v2");
const cases = {
  drift: [["widget.txt",original,drift]],
  match: [["widget.txt",original,original]],
  more: [
    ["LICENSE",file("Apache-2.0"),null],
    ["bin/run",file("./widget",493),file("./widget")],
    ["debug.log",null,file("debug")],
    ["notes.txt",file("v1"),file("version 1")],
    ["widget.txt",original,drift]
  ]
};
const kinds = ["MISSING_A","MISSING_B","SIZE_MISMATCH","CONTENT_MISMATCH","MODE_MISMATCH"];
const fields = [["hash",3],["mode",4],["size",2]];
const labels = [local("Extra in B","زائد في B"),local("Missing from B","ناقص في B"),
  local("Size","الحجم"),local("Digest","البصمة"),local("Permissions","الأذونات")];
let stage = "drift";
const repaired = new Set();
function element(tag,text,cls){
  const node=document.createElement(tag);
  node.textContent=text;
  if(cls) node.className=cls;
  return node;
}
function renderReport(){
  const totals=[0,0], files=[0,0], counts=kinds.map(()=>0);
  const findings=[];
  let pairs=0,exit=0;
  $("paths").replaceChildren();
  for(const [path,a,initial] of cases[stage]){
    const fixed=repaired.has(path), b=fixed?a:initial;
    const issues=[];
    function flag(id,detail=""){
      counts[id]++;
      issues.push(labels[id]);
      const code=[2,2,3,3,5][id];
      exit=exit?Math.min(exit,code):code;
      findings.push(kinds[id]+' "'+path+'"'+detail);
    }
    if(!a&&!b) { /* Keep a control for restoring a removed extra path. */ }
    else if(!a) flag(0);
    else if(!b) flag(1);
    else {
      pairs++;
      for(const [key,id] of fields) if(a[key]!==b[key]) flag(id," A="+a[key]+" B="+b[key]);
    }
    const row=element("div","","path");
    const name=element("code",path);
    row.append(name);
    [a,b].forEach((entry,i)=>{
      if(entry){files[i]++;totals[i]+=entry.size}
      const cell=element("div","","file");
      cell.dir="ltr";
      if(entry){
        cell.append(element("span",entry.size+" B"),element("span",entry.mode.toString(8).padStart(4,"0")));
        const digest=element("code",entry.hash.slice(0,8)+"…");
        if(i && a && entry.hash!==a.hash) digest.className="highlight";
        cell.append(digest);
      }else cell.textContent="—";
      row.append(cell);
    });
    const status=element("span",issues.length?issues.join(" + "):(!a?local("Removed","حُذف"):local("Match","متطابق")),"issue");
    row.append(status);
    if(stage==="more"){
      const toggle=element("button",fixed?local("Undo","تراجع"):local("Fix B","صحّح B"));
      toggle.setAttribute("aria-label",toggle.textContent+" "+path);
      toggle.onclick=()=>{
        if(fixed)repaired.delete(path);else repaired.add(path);
        renderReport();
        $("paths").querySelectorAll("button")[cases.more.findIndex(r=>r[0]===path)].focus({preventScroll:true});
      };
      row.append(toggle);
    }
    $("paths").append(row);
  }
  const status=exit?"MISMATCH":"IDENTICAL";
  const lines=[status,"A: "+files[0]+" files, "+totals[0]+" bytes","B: "+files[1]+" files, "+totals[1]+" bytes",
    "Paired paths: "+pairs,...kinds.map((kind,i)=>kind+": "+counts[i]),...findings];
  const report=$("report");
  report.replaceChildren(...lines.map((line,i)=>element("span",line+"\n",!i||i>=9||i>=4&&counts[i-4]?"lit":"")));
  $("exit").textContent="exit "+exit;
  $("notice").textContent=status+" · exit "+exit;
  $("explain").textContent=$("explain").dataset[stage];
  $("folderB").textContent=stage==="more"?"B/":stage+"/";
  $("folderA").textContent=stage==="more"?"A/":"a/";
  document.querySelectorAll("[data-stage]").forEach(btn=>btn.setAttribute("aria-pressed",btn.dataset.stage===stage));
}
document.querySelectorAll("[data-stage]").forEach(btn=>btn.onclick=()=>{
  stage=btn.dataset.stage;
  repaired.clear();
  renderReport();
});
renderReport();

for(const button of document.querySelectorAll(".command button")){
  const label=button.textContent;
  button.onclick=async()=>{
    const command=button.previousElementSibling;
    try{
      await navigator.clipboard.writeText(command.textContent);
      button.textContent=local("Copied","تم النسخ");
    }catch{
      const range=document.createRange();
      range.selectNodeContents(command);
      const selection=getSelection();
      selection.removeAllRanges();selection.addRange(range);
      button.textContent=document.execCommand("copy")?local("Copied","تم النسخ"):local("Select & copy","انسخ النص");
    }
    clearTimeout(button.resetLabel);
    button.resetLabel=setTimeout(()=>button.textContent=label,1800);
  };
}
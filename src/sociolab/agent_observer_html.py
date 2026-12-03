"""Self-contained offline society observer. No external scripts or network I/O."""
import json


def render_society_html(report,*,live=False):
    # The viewer is a private fictional observation artifact. Escape JSON
    # for a script-data context, and render every supplied label as text.
    if live and report["schema"]=="sociolab.society-scenario-observation.v13":
        raise ValueError("scenario comparison is an offline observation artifact")
    payload=json.dumps(report,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    payload=payload.replace("&","\\u0026").replace("<","\\u003c").replace(">","\\u003e")
    return (_PAGE.replace("__CONNECT_POLICY__","connect-src 'self';" if live else "")
        .replace("__SOCIETY_LIVE__","true" if live else "false")
        .replace("__SOCIETY_DATA__",payload))


_PAGE=r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; __CONNECT_POLICY__ base-uri 'none'; form-action 'none'">
<title>SocioLab · Society Observer</title>
<style>
:root{color-scheme:dark;--bg:#101720;--panel:#18232f;--ink:#edf2f8;--muted:#a6b5c6;--line:#344555;--blue:#69b3ed;--green:#67d3a4;--amber:#e2b477}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px system-ui,sans-serif}
main{max-width:1440px;margin:auto;padding:24px}header{display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap;margin-bottom:18px}
h1{font-size:24px;margin:0 0 4px}h2{font-size:16px;margin:0 0 12px}p{margin:6px 0}.muted,small{color:var(--muted)}
.controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:12px;background:var(--panel);border:1px solid var(--line);border-radius:10px}
button,select{background:#223345;color:var(--ink);border:1px solid var(--line);padding:7px 12px;border-radius:6px;font:inherit}button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid var(--blue)}input[type=range]{flex:1;min-width:100px;accent-color:var(--blue)}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px}.scenario-card{min-width:0;padding:10px;border:1px solid var(--line);border-radius:8px}.scenario-card h3{margin:0;font-size:15px}.scenario-card p{overflow-wrap:anywhere}.layout{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:14px;margin-top:14px}.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px;min-width:0}
svg{display:block;width:100%;height:auto;max-height:490px}.wide{grid-column:1/-1}.metrics{display:flex;flex-wrap:wrap;gap:18px;margin-bottom:8px}.metrics b{font-size:20px;color:var(--green)}.metrics div{min-width:75px}
table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:8px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}th{color:var(--muted);font-weight:500}
.scroll{max-height:320px;overflow:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:12px ui-monospace,monospace;margin:0}label{color:var(--muted)}#node-detail{min-height:45px;overflow-wrap:anywhere}#source{font-size:11px;overflow-wrap:anywhere;margin-top:12px}#events td:nth-child(3){min-width:180px}.row{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
@media(max-width:800px){main{padding:12px}.layout{grid-template-columns:1fr}.wide{grid-column:auto}}
</style>
</head>
<body><main>
<header><div><h1>SocioLab · Society Observer</h1><p class="muted" id="dataset"></p></div><small>Private fictional observation · no forecast or causal inference</small></header>
<section class="controls" aria-label="Replay controls">
<button id="prev" type="button" aria-label="Previous tick">◀</button><button id="play" type="button">Play</button><button id="next" type="button" aria-label="Next tick">▶</button>
<label for="tick">Time</label><input id="tick" type="range" min="0" value="0" step="1"><strong id="tick-label"></strong>
<label for="actor">Focus</label><select id="actor"></select><span id="scenario-control" hidden><label for="scenario-focus">Detail scenario</label> <select id="scenario-focus"></select></span><span id="live-controls" hidden><label><input id="follow" type="checkbox" checked> Follow latest</label> <span id="live-status" role="status"></span></span></section>
<div class="layout">
<section class="panel wide" id="scenario-panel" hidden><h2>Aligned scenario observations</h2><p class="muted">Each fictional run starts from the same committed history. No ranking or causal effect estimate. Evidence commands use the selected Detail scenario journal, not the parent journal. Replace the example path with that run’s journal from the manifest.</p><div class="scenario-grid" id="scenario-grid"></div><h3>Observed scenario divergence</h3><p class="muted">Compare shared-prefix actors, organizations and norm roots. Post-fork entities are local to each run, even when their generated IDs match. Connectivity is observed in the full network and projected onto common actors.</p><div class="row"><label for="divergence-pair">Scenario pair</label><select id="divergence-pair"></select></div><p id="divergence-first"></p><div class="scroll"><table><thead><tr><th>Domain</th><th>Observed differences at selected tick</th></tr></thead><tbody id="divergence-rows"></tbody></table></div><h3>Branch-local observations</h3><div class="scroll"><table><thead><tr><th>Run</th><th>Actors / organizations / norms / executed activities</th></tr></thead><tbody id="divergence-local"></tbody></table></div></section>
<section class="panel"><div class="row"><h2>Network evolution</h2><label for="layer">Layer</label><select id="layer"><option value="relation">Cooperation ties</option><option value="trust">Declared trust ties</option><option value="communication">Communication events</option><option value="conflict">Explicit conflict events</option><option value="interactions">Cooperation events</option><option value="participation">Person–activity incidence</option></select></div>
<div class="metrics" id="metrics"></div><svg id="graph" viewBox="0 0 640 430" role="img" aria-label="Observed network at the selected tick"></svg><p class="muted" id="changes"></p><p class="muted" id="graph-status"></p></section>
<section class="panel"><h2>Individual and joint evolution</h2><p id="node-detail"></p><svg id="trajectory" viewBox="0 0 640 270" role="img" aria-label="Selected person's observed behavior and cooperation degree"></svg><p class="muted">Aligned observed trajectories: declared behavior level and cooperation degree. Temporal association does not establish causality.</p></section>
<section class="panel wide"><h2>Observed phenomena</h2><div class="scroll"><table><thead><tr><th>Observation</th><th>State / change</th></tr></thead><tbody id="phenomena"></tbody></table></div><div class="row"><label for="case-select">Research case</label><select id="case-select"></select><a id="case-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open exact evidence JSON</a></div><pre id="case-command"></pre><p class="muted">Connected components are not inferred communities. Articulation points describe connectivity, not social influence. Joint changes do not establish causation.</p></section>
<section class="panel wide"><h2>Information and expressed group opinions</h2><p class="muted">Each row concerns an exact information root and an actual society or organization roster. No observed receipt does not mean ignorance; silence is not assent. Unanimous expression does not establish common knowledge, private belief or an authorized collective decision.</p><div class="scroll"><table><thead><tr><th>Information / scope</th><th>Roster</th><th>Endorse</th><th>Disagree</th><th>Uncertain / mixed</th><th>Received, no expression</th><th>No observed receipt</th><th>Agreement among expressers / all members</th></tr></thead><tbody id="information-profiles"></tbody></table></div></section>
<section class="panel wide"><h2>Actor evolution sequence</h2><p class="muted">Select the baseline and use the current time as the end. The selected actor's actual changes are shown in order, without a causal claim.</p><div class="row"><label for="sequence-start">Baseline tick</label><input id="sequence-start" type="number" min="0" max="0" value="0" step="1"><a id="sequence-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open interval evidence JSON</a></div><p id="sequence-status"></p><div class="scroll"><table><thead><tr><th>Tick</th><th>Dimensions</th><th>Realized changes</th></tr></thead><tbody id="sequence-steps"></tbody></table></div><pre id="sequence-command"></pre></section>
<section class="panel wide"><h2>Organization pair evolution sequence</h2><p class="muted">Choose two organizations formed at the baseline. Follow each organization’s own formation, roster history, charter, authority, credited resources and realized activities through quiet rounds and dissolution. Identical rosters do not imply identical organizations. Other affiliations and earlier norm receipts are not organizational succession or authority. Individual ballots and credited pledges are distinct from observed attendance and activity resource use.</p><div class="row"><label for="organization-sequence-start">Baseline tick</label><input id="organization-sequence-start" type="number" min="0" max="0" value="0" step="1"><label for="organization-sequence-pair">Organization pair</label><select id="organization-sequence-pair"></select><a id="organization-sequence-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open interval evidence JSON</a></div><p id="organization-sequence-status"></p><div class="scroll"><table><thead><tr><th>Tick</th><th>Organizations and members</th><th>Observed pair layers</th><th>Personal ties and changing organization context</th><th>Member state and changes</th><th>Other affiliations and prior norm receipts</th><th>Norm exchange, carried receipts and independent authority</th><th>Governance and resource commitments</th><th>Individual ballots, credited resources and participation</th><th>Formal relations, resource flows and joint settlements</th></tr></thead><tbody id="organization-sequence-steps"></tbody></table></div><pre id="organization-sequence-command"></pre></section>
<section class="panel wide"><h2>Norm persistence and institutional evolution</h2><p class="muted">Choose a norm observed by the selected end tick and a baseline. Silence, expressed support and governing authority are independent observations. Quiet rounds do not expire a norm. Directly linked alternatives retain distinct expressed positions and actual authority, including after organizational dissolution. Recipient context follows actual receipts, affiliations and incident relationships; exposure does not establish authority.</p><div class="row"><label for="norm-sequence-start">Baseline tick</label><input id="norm-sequence-start" type="number" min="0" max="0" value="0" step="1"><label for="norm-sequence-root">Norm</label><select id="norm-sequence-root"></select><a id="norm-sequence-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open interval evidence JSON</a></div><p id="norm-sequence-status"></p><div class="scroll"><table><thead><tr><th>Tick</th><th>Reception / latest expressed positions</th><th>New communication</th><th>Governing authority / realized feedback</th><th>Linked alternative positions and authority</th><th>Recipient context and organization diffusion</th></tr></thead><tbody id="norm-sequence-steps"></tbody></table></div><pre id="norm-sequence-command"></pre></section>
<section class="panel wide"><h2>Cross-layer evolution sequence</h2><p class="muted">Select a realized cross-layer change and a historical interval with at least one later observation. Follow its exact relationship endpoints, organization context and linked institutional feedback. Other incident changes are context, not evidence of a causal loop.</p><div class="row"><label for="cross-sequence-start">Baseline tick</label><input id="cross-sequence-start" type="number" min="0" max="0" value="0" step="1"><label for="cross-sequence-seed">Observed change</label><select id="cross-sequence-seed"></select><a id="cross-sequence-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open interval evidence JSON</a></div><p id="cross-sequence-status"></p><div class="scroll"><table><thead><tr><th>Tick</th><th>Endpoint behavior / relationship</th><th>Organization / authority context</th><th>Actual changes</th></tr></thead><tbody id="cross-sequence-steps"></tbody></table></div><pre id="cross-sequence-command"></pre></section>
<section class="panel wide"><h2>Macro structure evolution</h2><p class="muted">Select a realized structural change. Follow actual overlap through mergers, splits and reorganization. Disappearance ends the tracked structure; later similar structures are not automatically its descendants.</p><div class="row"><label for="structure-sequence-start">Baseline tick</label><input id="structure-sequence-start" type="number" min="0" max="0" value="0" step="1"><label for="structure-sequence-seed">Structural seed</label><select id="structure-sequence-seed"></select><a id="structure-sequence-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open interval evidence JSON</a></div><p id="structure-sequence-status"></p><div class="scroll"><table><thead><tr><th>Tick</th><th>Observed structures</th><th>Structural change</th><th>Member context</th></tr></thead><tbody id="structure-sequence-steps"></tbody></table></div><pre id="structure-sequence-command"></pre></section>
<section class="panel wide"><h2>Environment and social adaptation</h2><p class="muted">Choose an observed external institution and interval. Compare actual limits, offers, attendance, independent opportunities and social structure. Contraction episodes retain a fixed pre-contraction cohort; restoration of limits is not social recovery. Missing observations are not zero resources; co-occurring changes do not identify effects.</p><div class="row"><label for="environment-sequence-start">Baseline tick</label><input id="environment-sequence-start" type="number" min="0" max="0" value="0" step="1"><label for="environment-sequence-organizer">External institution</label><select id="environment-sequence-organizer"></select><a id="environment-sequence-link" hidden target="_blank" rel="noopener" style="color:var(--blue)">Open interval evidence JSON</a></div><p id="environment-sequence-status"></p><div class="scroll"><table><thead><tr><th>Tick</th><th>Observed limits</th><th>Actual activities</th><th>Social context</th><th>Constraint episode / fixed-cohort ties</th></tr></thead><tbody id="environment-sequence-steps"></tbody></table></div><pre id="environment-sequence-command"></pre></section>
<section class="panel wide"><h2>Institutions and resources</h2><p id="public-context"></p><p id="environment-limits" class="muted"></p><p id="population-transition" class="muted"></p><div class="scroll"><table><thead><tr><th>Organizer / activity</th><th>Status</th><th>Attended / invited</th><th>Capacity</th><th>Resource used / budget</th><th>Remaining</th><th>Source evidence</th></tr></thead><tbody id="institutions"></tbody></table></div></section>
<section class="panel wide"><h2>Voluntary collectives</h2><p class="muted">Explicit commitments; no inferred membership or automatic cooperation.</p><div class="scroll"><table><thead><tr><th>Group / charter / rule</th><th>State</th><th>Consents</th><th>Current members</th><th>Resource account</th><th>Proposal / evidence</th></tr></thead><tbody id="collectives"></tbody></table></div></section>
<section class="panel wide"><h2>Organization network and agreements</h2><p class="muted">Green links: active bilateral agreements. Blue dashed links: personal membership. Purple links: alliance membership. Amber/red arrows: declared competition/conflict. Resource transfers are historical, not inferred obligations.</p><svg id="organizations-graph" viewBox="0 0 640 300" role="img" aria-label="Organizations and membership" style="width:100%;max-height:300px"></svg><div class="scroll"><table><thead><tr><th>Parties / purpose</th><th>Status</th><th>Transferred / authorized</th><th>Activation / end</th><th>Source evidence</th></tr></thead><tbody id="agreements"></tbody></table></div><h3>Competition and conflict</h3><div class="scroll"><table><thead><tr><th>Source → target / purpose</th><th>Relation</th><th>Status</th><th>Evidence</th></tr></thead><tbody id="organization-stances"></tbody></table></div><h3>Multilateral alliances</h3><div class="scroll"><table><thead><tr><th>Purpose / parties</th><th>Status</th><th>Authorized / current members</th><th>Departure history</th><th>Evidence</th></tr></thead><tbody id="organization-alliances"></tbody></table></div><h3>Observed resource flows</h3><div class="scroll"><table><thead><tr><th>Source → target</th><th>Cumulative transferred units</th><th>Evidence</th></tr></thead><tbody id="organization-flows"></tbody></table></div><h3>Cross-organization joint activities</h3><div class="scroll"><table><thead><tr><th>Activity / parties</th><th>State / approvals</th><th>Reserved ceilings / actual charges</th><th>Attendance</th><th>Evidence</th></tr></thead><tbody id="joint-activities"></tbody></table></div></section>
<section class="panel wide"><h2>Open membership admissions</h2><p class="muted">Applications and invitations need independent individual and organizational consent. Membership is not a personal cooperation edge.</p><div class="scroll"><table><thead><tr><th>Organization / person</th><th>Path</th><th>Status</th><th>Request / resolution</th><th>Evidence</th></tr></thead><tbody id="membership-admissions"></tbody></table></div></section>
<section class="panel wide"><h2>Organizational strategy evolution</h2><p class="muted">Advice is an observed recommendation, not authority. Only member-ratified strategic revisions become current.</p><div class="scroll"><table><thead><tr><th>Organization</th><th>Current goal / strategy</th><th>Latest advice</th><th>Adopted history</th><th>Evidence</th></tr></thead><tbody id="organization-strategies"></tbody></table></div></section>
<section class="panel wide"><h2>Delegated organizational activities</h2><p class="muted">Member-ratified, strategy-bound mandates. Costs are actual attendance costs; unused authorized ceilings are not spent.</p><div class="scroll"><table><thead><tr><th>Organization / mandate</th><th>Authority / status</th><th>Budget / actions</th><th>Actual executions</th><th>Evidence</th></tr></thead><tbody id="organization-mandates"></tbody></table></div></section>
<section class="panel wide"><h2>Organization negotiation mandates</h2><p class="muted">Commitment ceilings limit authority, not actual treasury spending. Delegated decisions carry their original grant and decision records.</p><div class="scroll"><table><thead><tr><th>Organization / counterparties</th><th>Status / scope</th><th>Commitment / actions</th><th>Negotiations</th><th>Evidence</th></tr></thead><tbody id="negotiation-mandates"></tbody></table></div></section>
<section class="panel wide"><h2>Collective governance</h2><p class="muted">Member-approved activities and persistent fictional resource accounts. No real financial assets.</p><div class="scroll"><table><thead><tr><th>Group / motion / rule</th><th>Motion state</th><th>Electorate / votes</th><th>Requested / credited / spent</th><th>Execution</th><th>Source evidence</th></tr></thead><tbody id="governance"></tbody></table></div></section>
<section class="panel wide"><h2>Dialogue and negotiation</h2><p class="muted">Explicit declared speech acts, not inferred sentiment. Message bodies remain private.</p><div class="scroll"><table><thead><tr><th>Sender → recipient</th><th>Speech act</th><th>Topic</th><th>Referenced speech act</th><th>Source evidence</th></tr></thead><tbody id="dialogue"></tbody></table></div></section>
<section class="panel wide"><div class="row"><h2>Committed events</h2><label for="event-filter">Scope</label><select id="event-filter"><option value="all">All events at this tick</option><option value="actor">Focused actor</option></select></div><div class="scroll"><table><thead><tr><th>Receipt / record</th><th>Kind</th><th>Observed payload</th><th>Evidence</th></tr></thead><tbody id="events"></tbody></table></div></section>
</div><p id="source" class="muted"></p>
</main>
<script id="society-data" type="application/json">__SOCIETY_DATA__</script>
<script>
"use strict";
const data=JSON.parse(document.getElementById("society-data").textContent);
const $=id=>document.getElementById(id), comparison=data.schema==="sociolab.society-scenario-observation.v13";
let frames=comparison?data.scenarios[0].frames:data.frames;
let actors=[];const ns="http://www.w3.org/2000/svg";
const live=__SOCIETY_LIVE__;
let index=live?frames.length-1:0, timer=null;
const tick=$("tick"), actor=$("actor"), layer=$("layer"), filter=$("event-filter");
tick.max=frames.length-1;
$("dataset").textContent=comparison?"Scenarios from "+data.source_dataset_id+" · shared start T"+data.start_tick:data.dataset_id;
if(comparison){
 $("scenario-panel").hidden=false;$("scenario-control").hidden=false;
 for(const [i,pair] of data.divergence.first_observed_differences.entries()){
  const option=document.createElement("option");option.value=String(i);option.textContent=pair.runs.join(" / ");$("divergence-pair").append(option);
 }
 $("divergence-pair").addEventListener("change",()=>showDivergence());
 for(const [i,scenario] of data.scenarios.entries()){const option=document.createElement("option");option.value=String(i);option.textContent=scenario.run_id;$("scenario-focus").append(option)}
 $("scenario-focus").addEventListener("change",()=>{frames=data.scenarios[Number($("scenario-focus").value)].frames;caseSelectionTick=null;render()});
}
function syncActors(){
 const next=Array.from(new Set((comparison?data.scenarios.flatMap(s=>s.frames):frames).flatMap(f=>f.personal.map(p=>p.actor)))).sort();
 if(JSON.stringify(next)===JSON.stringify(actors))return;
 const prior=actor.value;actors=next;actor.replaceChildren();
 for(const name of actors){const option=document.createElement("option");option.value=name;option.textContent=name;actor.append(option)}
 if(actors.includes(prior))actor.value=prior;
}
function svg(parent,name,attrs={},value=null){const el=document.createElementNS(ns,name);for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));if(value!==null)el.textContent=value;parent.append(el);return el}
function text(parent,x,y,value,attrs={}){return svg(parent,"text",{x,y,fill:"#edf2f8","font-size":12,...attrs},value)}
function tableRow(parent,values){const tr=document.createElement("tr");for(const value of values){const td=document.createElement("td");td.textContent=String(value);tr.append(td)}parent.append(tr)}
function metric(title,value){const cell=document.createElement("div"), b=document.createElement("b"), label=document.createElement("small");b.textContent=value;label.textContent=title;cell.append(b,document.createElement("br"),label);$("metrics").append(cell)}
function drawNetwork(root,frame,markerId){
 const g=frame.graphs[layer.value],focus=actor.value,positions=new Map();
 root.replaceChildren();
 const affiliation=layer.value==="participation", cx=320,cy=affiliation?172:215,rx=245,ry=affiliation?118:160;
 actors.forEach((a,i)=>{const angle=-Math.PI/2+2*Math.PI*i/actors.length;positions.set(a,[cx+rx*Math.cos(angle),cy+ry*Math.sin(angle)])});
 g.activities.forEach((a,i)=>positions.set(a,[60+520*(i+.5)/g.activities.length,374]));
 const defs=svg(root,"defs"), marker=svg(defs,"marker",{id:markerId,markerWidth:8,markerHeight:8,refX:7,refY:3,orient:"auto"});svg(marker,"path",{d:"M0 0 L7 3 L0 6 Z",fill:"#8ca9c0"});
 for(const e of g.edges){
  const a=positions.get(e.source),b=positions.get(e.target);if(!a||!b)throw Error("Unmapped observed endpoint");
  const dx=b[0]-a[0],dy=b[1]-a[1],length=Math.hypot(dx,dy),inFocus=e.source===focus||e.target===focus;
  const offset=g.directed?13:0;
  const line=svg(root,"line",{x1:a[0],y1:a[1],x2:b[0]-offset*dx/length,y2:b[1]-offset*dy/length,stroke:inFocus?"#67d3a4":"#8ca9c0","stroke-width":inFocus?3:1.6,opacity:inFocus?1:.55,...(g.directed?{"marker-end":"url(#"+markerId+")"}:{})});
  svg(line,"title",{},e.source+" → "+e.target+" | "+e.strength+" | "+e.evidence.join(", "));
 }
 for(const a of g.persons){const [x,y]=positions.get(a),group=svg(root,"g",{tabindex:0,role:"button","aria-label":"Focus "+a});svg(group,"circle",{cx:x,cy:y,r:a===focus?13:10,fill:a===focus?"#67d3a4":"#69b3ed",stroke:"#101720","stroke-width":2});text(group,x,y+27,a,{"text-anchor":"middle"});const select=()=>{actor.value=a;render()};group.addEventListener("click",select);group.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();select()}})}
 for(const a of g.activities){const [x,y]=positions.get(a);svg(root,"rect",{x:x-8,y:y-8,width:16,height:16,rx:2,fill:"#e2b477"});const item=frame.institutional.find(p=>p.activity===a);text(root,x,y+27,item?item.organizer:a,{"text-anchor":"middle","font-size":11})}
}
function drawGraph(frame){
 const g=frame.graphs[layer.value];
 drawNetwork($("graph"),frame,"detail-arrow");
 $("metrics").replaceChildren();metric("People",g.persons.length);metric("Edges",g.edges.length);metric("Activities",g.activities.length);
 const persistent=layer.value==="relation"||layer.value==="trust", d=layer.value==="trust"?frame.trust_changes:frame.relation_changes;
 $("changes").textContent=persistent?(d?(layer.value==="trust"?"Declared trust":"Cooperation")+" state since previous tick: +"+d.added.length+" / −"+d.removed.length+" / reweighted "+d.reweighted.length:"Initial relationship state."):"Events in this observation window only.";
 $("graph-status").textContent=g.status==="NO_WINDOW"?"No interaction window exists at tick zero.":(g.coverage_complete?"Complete declared coverage":"Incomplete coverage")+" · active population · event edges are not persistent ties";
}
function drawTrajectory(frame){
 const root=$("trajectory"), focus=actor.value, row=frame.personal.find(p=>p.actor===focus);root.replaceChildren();
 $("node-detail").textContent=row?focus+" · declared behavior "+row.behavior+" · cooperation degree "+row.cooperation_degree+" · goal: "+row.goal:focus+" · not present at this tick";
 const past=frames.slice(0,index+1).map(f=>f.personal.find(p=>p.actor===focus));
 const count=frames.length, x=i=>50+560*i/Math.max(1,count-1), degreeMax=Math.max(1,actors.length-1);
 for(const band of [{label:"Behavior (0–4)",key:"behavior",max:4,top:32,color:"#69b3ed"},{label:"Degree (0–"+degreeMax+")",key:"cooperation_degree",max:degreeMax,top:155,color:"#67d3a4"}]){
  text(root,50,band.top-12,band.label,{"font-size":13});
  for(const fraction of [0,.5,1]){const y=band.top+80*(1-fraction);svg(root,"line",{x1:50,x2:610,y1:y,y2:y,stroke:"#344555"});text(root,42,y+4,Math.round(fraction*band.max),{"text-anchor":"end",fill:"#a6b5c6"})}
  const y=value=>band.top+80*(1-value/band.max);
  const points=past.map((p,i)=>p?x(i)+","+y(p[band.key]):null).filter(p=>p!==null);
  if(points.length)svg(root,"polyline",{points:points.join(" "),fill:"none",stroke:band.color,"stroke-width":2.5});
  if(row)svg(root,"circle",{cx:x(index),cy:y(row[band.key]),r:4,fill:band.color});
 }
 svg(root,"line",{x1:x(index),x2:x(index),y1:32,y2:236,stroke:"#a6b5c6","stroke-dasharray":"4 4"});text(root,50,260,"T"+frames[0].tick);text(root,610,260,"T"+frames[count-1].tick,{"text-anchor":"end"});
}
const caseKinds=["component_splits","component_merges","articulation_gained","articulation_lost",
 "isolated_gained","isolated_lost","behavior_changes","simultaneous_behavior_degree_changes","behavior_dispersion_direction",
 "organization_changes","organization_membership_changes","simultaneous_membership_behavior_changes","environment_changes","population_changes",
 "goal_changes","relationship_changes","actor_coevolution","information_relays",
 "information_restatements","information_stance_changes","information_group_changes",
    "cooperation_circle_changes","organization_formations","organization_activity_feedback",
 "organization_pair_changes","organization_structure_changes","norm_conduct_feedback","norm_alternative_changes","norm_institutionalization_changes","norm_organization_diffusion_changes","cross_layer_evolution"];
function caseJournalPath(){return comparison?'"path/to/selected-scenario-journal.json"':'"path/to/public-journal.json"'}
function selectCase(){
 const frame=frames[index], choice=$("case-select").value, link=$("case-link");
 if(!choice){link.hidden=true;$("case-command").textContent="Select an observed change to retain its evidence.";return}
 const [kind,item]=choice.split(":");
 const query=new URLSearchParams({tick:String(frame.tick),kind,index:item,anchor:frame.journal_hash});
 link.href="/case?"+query;link.hidden=!live;
 $("case-command").textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+frame.tick+
  " --kind "+kind+" --index "+item+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
let caseSelectionTick=null;
function caseOptions(frame){
 const select=$("case-select"), prior=caseSelectionTick===frame.tick?select.value:"";
 caseSelectionTick=frame.tick;
 select.replaceChildren();
 const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="Select observed phenomenon";select.append(placeholder);
 const changes=frame.phenomena.transitions;
 if(changes&&(!comparison||frame.tick>data.start_tick))for(const kind of caseKinds){
  const value=kind==="actor_coevolution"?changes.actor_evolution.filter(s=>s.dimensions.length>=2):changes[kind];
  const items=kind==="behavior_dispersion_direction"?(value==="UNCHANGED"?[]:[value]):value;
  for(const [i,item] of items.entries()){
   const option=document.createElement("option");option.value=kind+":"+i;
   option.textContent=kind.replaceAll("_"," ")+" · "+JSON.stringify(item);select.append(option)
  }
 }
 if(Array.from(select.options).some(o=>o.value===prior))select.value=prior;
 selectCase();
}
function showPhenomena(frame){
 const body=$("phenomena"), state=frame.phenomena.state, change=frame.phenomena.transitions;
 body.replaceChildren();
 const groups=rows=>rows.map(g=>"["+g.join(", ")+"]").join(" · ");
 tableRow(body,["Connected components ("+state.components.length+")",groups(state.components)]);
 for(const circle of state.cooperation_circles)tableRow(body,["Structural cooperation circle",
  groups([circle.members])+" · "+circle.ties.length+" ties · same roster since T"+circle.same_roster_since_tick]);
 const orgNames=new Map(frame.organization_network.nodes.map(n=>[n.id,n.name+" ("+n.id+")"]));
 const orgGroups=rows=>groups(rows.map(row=>row.map(id=>orgNames.get(id))));
 for(const [layer,network] of Object.entries(state.organization_structure)){
  tableRow(body,["Organization network · "+layer.replaceAll("_"," "),
   "Groups: "+(orgGroups(network.components.map(c=>c.members))||"None")+
   " · Isolated: "+(network.isolated_organizations.map(id=>orgNames.get(id)).join(", ")||"None")+
   " · Bridges: "+(orgGroups(network.bridge_pairs)||"None")+
   " · Articulation: "+(network.articulation_organizations.map(id=>orgNames.get(id)).join(", ")||"None")]);
 }
 for(const pair of state.norm_alternatives){
  const support=Object.entries(pair.support_groups).map(([k,v])=>k.replaceAll("_"," ")+": "+(v.join(", ")||"None")).join(" · ");
  tableRow(body,["Explicit norm alternatives",pair.original.record_id+" / "+pair.alternative.record_id+
   " · "+support+" · Actual supporter relations: "+JSON.stringify(pair.connections)+
   " · Expressed positions, not inferred incompatibility"]);
 }
 for(const item of state.norm_organization_diffusion){
  const name=id=>orgNames.get(id)??id;
  const summaries=item.organizations.map(r=>name(r.organization)+" ("+r.organization_status+")"+
   " · Receivers: "+(r.current_received_members.join(", ")||"None")+
   " · First affiliated delivery: "+(r.first_affiliated_delivery?"T"+r.first_affiliated_delivery.tick:"None")+
   " · Motions: "+r.motions.map(m=>m.status+(m.governing?" (governing)":"")).join(", "));
  tableRow(body,["Cross-organization norm exposure",item.norm.record_id+" · "+summaries.join(" / ")+
   " · Governing: "+(item.governing_organizations.map(r=>name(r.organization)).join(", ")||"None")+
   " · Linked alternative authorities: "+JSON.stringify(item.linked_alternative_authorities)+
   " · Exposure is not collective adoption"]);
 }
 tableRow(body,["Articulation points",state.articulation_points.join(", ")||"None"]);
 tableRow(body,["Bridge ties",groups(state.bridges)||"None"]);
 tableRow(body,["Isolates",state.isolated_actors.join(", ")||"None"]);
 tableRow(body,["Declared behavior distribution",state.behavior_distribution.map(b=>b.level+": "+b.count).join(" · ")]);
 const d=state.behavior_pairwise_absolute_distance;
 tableRow(body,["Mean absolute pairwise behavior difference",d.pair_count?(d.sum/d.pair_count).toFixed(3):"Not comparable"]);
 for(const row of state.expressed_information_stances){
  tableRow(body,["Latest delivered stance: "+row.actor+" · "+row.information_record_id,
   row.stances.join(" + ")+" · T"+row.tick+" · "+row.expressions.map(e=>e.speech_act_record_id).join(", ")]);
 }
 if(change){
  for(const row of change.component_splits)tableRow(body,["Component split",groups([row.before])+" → "+groups(row.after)]);
  for(const row of change.component_merges)tableRow(body,["Component merge",groups(row.before)+" → "+groups([row.after])]);
  for(const item of change.cooperation_circle_changes)tableRow(body,["Cooperation circle "+item.kind.replaceAll("_"," "),
   (groups(item.before.map(c=>c.members))||"None")+" → "+(groups(item.after.map(c=>c.members))||"None")+
   " · Population +"+item.population_arrivals.join(", ")+" / −"+item.population_departures.join(", ")]);
  if(change.articulation_gained.length)tableRow(body,["Articulation gained",change.articulation_gained.join(", ")]);
  if(change.articulation_lost.length)tableRow(body,["Articulation lost",change.articulation_lost.join(", ")]);
  if(change.isolated_gained.length)tableRow(body,["Became isolated",change.isolated_gained.join(", ")]);
  if(change.isolated_lost.length)tableRow(body,["No longer isolated",change.isolated_lost.join(", ")]);
  tableRow(body,["Behavior dispersion direction",change.behavior_dispersion_direction]);
  for(const p of change.behavior_changes)tableRow(body,["Behavior changed: "+p.actor,p.before+" → "+p.after]);
  for(const p of change.simultaneous_behavior_degree_changes)tableRow(body,["Joint observed change: "+p.actor,"behavior "+p.behavior_delta+", degree "+p.degree_delta]);
  for(const p of change.goal_changes)tableRow(body,["Goal changed: "+p.actor,p.before+" → "+p.after]);
  for(const r of change.relationship_changes)tableRow(body,[r.layer+" changed: "+r.source+(r.layer==="trust"?" → ":" ↔ ")+r.target,
   (r.before===null?"No positive tie":r.before)+" → "+(r.after===null?"No positive tie":r.after)]);
  for(const p of change.actor_evolution.filter(s=>s.dimensions.length>=2)){
   tableRow(body,["Coupled evolution: "+p.actor+" · "+p.dimensions.join(" + "),
    JSON.stringify({personal:p.personal_changes,stances:p.stance_changes,relationships:p.relationship_changes,membership:p.membership_changes,degree:p.cooperation_degree})]);
  }
  for(const relay of change.information_relays)tableRow(body,["Delivered information relay",
   relay.path.map(p=>"T"+p.tick+" "+p.sender+" → "+p.target+" ("+p.act+")").join(" · ")+" · "+relay.root_speech_act_record_id]);
  for(const item of change.information_restatements)tableRow(body,["Information restatement",
   item.actor+" → "+item.target+" · "+item.reference_record_id+" → "+item.speech_act_record_id+" · new wording"]);
  for(const item of change.information_stance_changes)tableRow(body,["Expressed stance change: "+item.actor,
   (item.before?item.before.stances.join(" + "):"Not previously expressed")+" → "+item.after.stances.join(" + ")+" · "+item.information_record_id]);
  for(const item of change.information_group_changes){
   const pairs=rows=>rows.map(p=>p.join(" / ")).join(", ")||"None";
   tableRow(body,[(["norm_proposal","norm_alternative"].includes(item.root_act)?"Norm expression change":"Group expression change")+" · "+item.information_record_id+" · "+(item.organization??"Society"),
    "Converged: "+pairs(item.converged_pairs)+" · Diverged: "+pairs(item.diverged_pairs)+
    " · Roster +"+item.members_added.join(", ")+" / −"+item.members_removed.join(", ")+
    " · Unanimous expression: "+(item.before?.unanimous_expressed_stance??"None")+
    " → "+(item.after?.unanimous_expressed_stance??"None")]);
  }
  for(const item of change.cross_layer_evolution){
   const e=item.relationship,refs=item.transition_indices;
   const evidence=Object.entries(refs).filter(([k,v])=>v.length).map(([k,v])=>k.replaceAll("_"," ")+": "+v.length).join(" · ");
   tableRow(body,["Cross-layer evolution · "+e.layer+" · "+e.source+" / "+e.target,
    "Observed dimensions: "+item.dimensions.join(" + ")+" · Organizations: "+item.organizations.join(", ")+
    " · Norm roots: "+(item.norm_record_ids.join(", ")||"None")+
    " · Evidence: "+e.evidence_record_ids.join(", ")+" · "+evidence+
    " · Shared evidence, not a causal chain"]);
  }
  for(const item of change.norm_organization_diffusion_changes){
   tableRow(body,["Cross-organization norm evolution",item.norm.record_id+
    " · Delivered: "+JSON.stringify(item.deliveries)+
    " · Already-informed joining members: "+JSON.stringify(item.membership_exposure)+
    " · Governing before: "+JSON.stringify(item.before?.governing_organizations??[])+
    " · Governing after: "+JSON.stringify(item.after.governing_organizations)+
    " · Linked alternatives: "+JSON.stringify(item.after.linked_alternative_authorities)+
    " · Independent decisions, not an inferred institutional transfer"]);
  }
  for(const item of change.norm_institutionalization_changes){
   const a=item.after, norm=item.norm, names=frame.organization_network.nodes.find(n=>n.id===a.organization);
   tableRow(body,["Norm institutionalization · "+item.phase.replaceAll("_"," "),
    (names?.name??a.organization)+" · Norm "+norm.record_id+" · Motion "+a.motion_record_id+
    " · "+a.status+" · Governing: "+a.governing+
    " · Votes: "+JSON.stringify(a.votes)+" · Member evolution: "+JSON.stringify(item.member_evolution)+
    " · Actual activity: "+(item.activity_feedback?JSON.stringify(item.activity_feedback.execution):"None")+
    " · Observed authority and feedback, not a causal claim"]);
  }
  for(const item of change.norm_alternative_changes){
   tableRow(body,["Norm alternative evolution",item.original.record_id+" / "+item.alternative.record_id+
    " · Support: "+JSON.stringify(item.after.support_groups)+
    " · Position changes: "+JSON.stringify(item.position_changes)+
    " · Actual relationship changes: "+JSON.stringify(item.relationship_changes)+
    " · Population +"+item.population_arrivals.join(", ")+" / −"+item.population_departures.join(", ")+
    " · Not evidence of causal exclusion"]);
  }
  for(const item of change.norm_conduct_feedback){
   const report=item.report, action=report.message, conduct=report.conduct;
   tableRow(body,["Norm conduct · "+item.phase.replaceAll("_"," "),
    action.sender+" · "+action.act.replaceAll("_"," ")+" · report T"+action.tick+
    " · Norm "+report.norm.record_id+" · Conduct context T"+conduct.tick+
    " · Known before round: "+report.norm.known_before_conduct_round+
    " · Declared behavior "+conduct.personal_state.behavior+
    " · Actual events: "+JSON.stringify(conduct.events)+
    (item.feedback?" · Feedback: "+item.feedback.sender+" "+item.feedback.act+" T"+item.feedback.tick:"")+
    " · Subsequent/contextual actor changes: "+JSON.stringify(item.actor_evolution)+
    " · Self-report, not verified compliance"]);
  }
  for(const item of change.organization_formations){
   const context=item.before_proposal;
   tableRow(body,["Voluntary organization formation · "+item.name,
    "Proposal T"+item.proposal_tick+" → formed T"+item.formation_tick+" · Founders: "+item.founders.join(", ")+
    " · Prior circles: "+(groups(context.circles.map(c=>c.circle.members))||"None")+
    " · Prior founder ties: "+context.founder_ties.length+
    " · Acceptance records: "+item.acceptances.map(a=>a.actor+" T"+a.tick).join(", ")+
    " · Coattendance: "+item.coattendance.length+" · Goal changes: "+item.founder_goal_changes.length]);
  }
  for(const item of change.organization_activity_feedback){
   const a=item.execution;
   const structure=item.party_structure.map(p=>p.organization+": "+p.before.cooperation_ties.length+" → "+
    p.after.cooperation_ties.length+" ties · "+p.before.circle_overlaps.length+" → "+p.after.circle_overlaps.length+" circle overlaps").join(" / ");
   tableRow(body,["Collective activity feedback · "+a.activity_type+" · "+item.phase.replaceAll("_"," "),
    "Executed T"+a.tick+" · "+a.authority_kind+" · "+a.status+" · Attended: "+(a.attended.join(", ")||"None")+
    " · Invited: "+a.invited.join(", ")+" · Cooperation actions: "+a.cooperation_actions.length+
    " · Member changes: "+item.member_changes.length+" · Relationship changes: "+item.relationship_changes.length+
    " · "+structure+" · Temporal observation, not an attributed effect"]);
  }
  for(const item of change.organization_structure_changes){
   tableRow(body,["Organization structure · "+item.layer.replaceAll("_"," ")+" · "+item.kind.replaceAll("_"," "),
    (orgGroups(item.before.map(c=>c.members))||"None")+" → "+(orgGroups(item.after.map(c=>c.members))||"None")+
    " · Changed pair evidence: "+item.pair_changes.length+
    " · Formed: "+item.organizations_formed.map(id=>orgNames.get(id)).join(", ")+
    " · Dissolved: "+item.organizations_dissolved.map(id=>orgNames.get(id)).join(", ")+
    " · Connectivity, not a new formal alliance"]);
  }
  for(const item of change.organization_pair_changes){
   const names=item.organizations.map(id=>{
    const group=frame.organization_network.nodes.find(n=>n.id===id);
    return group?group.name:id;
   });
   const layers=item.changed_layers.map(key=>key.replaceAll("_"," ")+": "+
    JSON.stringify(item.before[key])+" → "+JSON.stringify(item.after[key])).join(" · ");
   tableRow(body,["Organization pair evolution · "+names.join(" / "),layers+
    " · Actual relationship changes: "+item.relationship_changes.length+
    " · Affiliation changes: "+item.membership_changes.length+
    " · Population arrivals: "+item.population_arrivals.join(", ")+
    " · Population departures: "+item.population_departures.join(", ")+
    " · Observed layers, not inferred organizational relations"]);
  }
  for(const kind of ["organization_changes","organization_membership_changes","simultaneous_membership_behavior_changes","environment_changes","population_changes"])
   for(const item of change[kind])tableRow(body,[kind.replaceAll("_"," "),JSON.stringify(item)]);
 }
}
function showInformationProfiles(frame){
 const body=$("information-profiles");body.replaceChildren();
 const names=new Map(frame.organization_network.nodes.map(n=>[n.id,n.name]));
 for(const p of frame.phenomena.state.information_profiles){
  for(const s of p.scopes){
   const g=s.groups;
   const root=["norm_proposal","norm_alternative"].includes(p.root_act)?(p.root_act==="norm_alternative"?"Norm alternative to "+p.alternative_to+" by ":"Norm proposal by ")+p.root_sender+" at T"+p.root_tick+" · ":"";
   tableRow(body,[root+(p.topic??"Unspecified topic")+" · "+p.information_record_id+" · "+
    (s.scope==="society"?"Society":names.get(s.organization)+" ("+s.organization+")"),
    s.members.join(", "),g.endorse.join(", ")||"—",g.disagree.join(", ")||"—",
    (g.uncertain.join(", ")||"—")+" / "+(g.mixed.join(", ")||"—"),
    g.received_without_expression.join(", ")||"—",g.no_observed_receipt.join(", ")||"—",
    (s.shared_expressed_stance??"None")+" / "+(s.unanimous_expressed_stance??"None")]);
  }
 }
 if(!frame.phenomena.state.information_profiles.length)
  tableRow(body,["No explicitly discussed or relayed information yet","—","—","—","—","—","—","—"]);
}
function showSequence(frame){
 const input=$("sequence-start"), body=$("sequence-steps"), link=$("sequence-link"), command=$("sequence-command");
 const minimum=frames[0].tick, end=frame.tick, focus=actor.value;
 input.min=minimum;input.max=Math.max(minimum,end-2);input.disabled=end-minimum<2;
 let start=Number(input.value);
 if(!Number.isInteger(start)||start<minimum||start>Number(input.max)){start=minimum;input.value=String(start)}
 body.replaceChildren();link.hidden=true;command.textContent="";
 const interval=frames.slice(start-minimum,index+1), baseline=interval[0], dimensions=new Set();
 let steps=0;
 const continuous=interval.every(f=>f.personal.some(p=>p.actor===focus));
 for(const item of interval.slice(1)){
  for(const s of item.phenomena.transitions.actor_evolution.filter(p=>p.actor===focus)){
   steps++;s.dimensions.forEach(d=>dimensions.add(d));
   tableRow(body,["T"+item.tick,s.dimensions.join(" + "),JSON.stringify({personal:s.personal_changes,stances:s.stance_changes,
    relationships:s.relationship_changes,membership:s.membership_changes,degree:s.cooperation_degree})]);
  }
 }
 $("sequence-status").textContent=focus+" · T"+start+"–T"+end+" · "+steps+" changed ticks · "+
  (Array.from(dimensions).join(" + ")||"No observed change")+
  (continuous?"":" · Actor not continuously present");
 if(!continuous||end-start<2||steps<2||dimensions.size<2)return;
 const item=baseline.personal.findIndex(p=>p.actor===focus);
 const query=new URLSearchParams({tick:String(end),kind:"actor_sequence",index:String(item),anchor:frame.journal_hash,start_tick:String(start)});
 link.href="/case?"+query;link.hidden=!live;
 command.textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+end+
  " --kind actor_sequence --index "+item+" --start-tick "+start+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
function showOrganizationSequence(frame){
 const input=$("organization-sequence-start"), select=$("organization-sequence-pair"),
  body=$("organization-sequence-steps"), link=$("organization-sequence-link"), command=$("organization-sequence-command");
 const minimum=frames[0].tick,end=frame.tick;
 input.min=minimum;input.max=Math.max(minimum,end-2);input.disabled=end-minimum<2;
 let start=Number(input.value);
 if(!Number.isInteger(start)||start<minimum||start>Number(input.max)){start=minimum;input.value=String(start)}
 const interval=frames.slice(start-minimum,index+1), baseline=interval[0], prior=select.value;
 const nodes=baseline.organization_network.nodes.filter(n=>n.status==="formed").sort((a,b)=>a.id<b.id?-1:a.id>b.id?1:0);
 const pairs=[];
 select.replaceChildren();
 for(let i=0;i<nodes.length;i++)for(let j=i+1;j<nodes.length;j++){
  const pair=[nodes[i].id,nodes[j].id];pairs.push(pair);
  const option=document.createElement("option");option.value=JSON.stringify(pair);
  option.textContent=nodes[i].name+" ("+nodes[i].id+") / "+nodes[j].name+" ("+nodes[j].id+")";select.append(option);
 }
 if(Array.from(select.options).some(o=>o.value===prior))select.value=prior;
 body.replaceChildren();link.hidden=true;command.textContent="";
 select.disabled=!pairs.length||end-start<2;
 if(select.disabled){
  $("organization-sequence-status").textContent="Select a baseline with two formed organizations and at least two subsequent rounds.";return;
 }
 const pair=pairs[select.selectedIndex], key=JSON.stringify(pair), match=row=>JSON.stringify(row.organizations)===key;
 const historicalMembers=new Set(),partyMembers=new Map(pair.map(id=>[id,new Set()]));
 let previousAgreements=new Map(),previousFormal=new Map(),previousConnectivity=new Map();
 for(const f of interval){
  const active=new Set(f.personal.map(p=>p.actor));
  const groups=pair.map(id=>{
   const node=f.organization_network.nodes.find(n=>n.id===id),g=f.collectives.find(g=>g.proposal_record_id===id);
   const members=f.organization_network.memberships.filter(m=>m.organization===id).map(m=>m.person).sort();
   const history=partyMembers.get(id);
   for(const a of members)history.add(a);
   return {id,name:node.name,status:node.status,members,former:[...history].filter(a=>active.has(a)&&!members.includes(a)).sort(),
    proposer:g.proposer,formed:g.formed_tick,closed:g.closed_tick,consents:g.consents,constitution:g.constitution_record_id,
    charter:g.charter,rule:g.activity_rule,versions:g.constitution_history,
    authorities:f.phenomena.state.norm_institutionalizations.filter(r=>r.organization===id)};
  });
  const members=new Set(groups.flatMap(g=>g.members));
  for(const a of members)historicalMembers.add(a);
  const scope=historicalMembers;
  const context=f.phenomena.state.organization_pair_contexts.find(match)?.context;
  const change=f.tick===start?null:f.phenomena.transitions;
  const pairChange=change?.organization_pair_changes.find(match);
  const connectionChanges=[];
  if(pairChange?.changed_layers.includes("personal_connections")){
   const key=r=>JSON.stringify([r.layer,r.source,r.target]);
   const old=new Map(pairChange.before.personal_connections.map(r=>[key(r),r]));
   const current=new Map(pairChange.after.personal_connections.map(r=>[key(r),r]));
   const edge=(observation,r)=>observation.graphs[r.layer==="cooperation"?"relation":"trust"].edges.find(e=>
    r.layer==="cooperation"?[e.source,e.target].sort().join("\\u0000")===[r.source,r.target].join("\\u0000"):
     e.source===r.source&&e.target===r.target)??null;
   const prior=frames[f.tick-minimum-1];
   for(const id of [...new Set([...old.keys(),...current.keys()])].sort()){
    const before=old.get(id)??null,after=current.get(id)??null;
    if(JSON.stringify(before)===JSON.stringify(after))continue;
    const r=after??before, endpoints=[r.source,r.target];
    connectionChanges.push({layer:r.layer,source:r.source,target:r.target,
     before_context:before,after_context:after,before_edge:edge(prior,r),after_edge:edge(f,r),
     relationship_change:pairChange.relationship_changes.find(e=>key(e)===id)??null,
     membership_changes:pairChange.membership_changes.filter(m=>endpoints.includes(m.person)),
     population_arrivals:pairChange.population_arrivals.filter(p=>endpoints.includes(p)),
     population_departures:pairChange.population_departures.filter(p=>endpoints.includes(p))});
   }
  }
  const layers=context?Object.entries(context).map(([k,v])=>k.replaceAll("_"," ")+": "+JSON.stringify(v)).join(" · "):"No observed pair connections";
  const personal=f.personal.filter(p=>scope.has(p.actor)).map(p=>p.actor+(members.has(p.actor)?"":" (former member)")+": behavior "+p.behavior+" · goal "+p.goal).join(" / ");
  const memberTies=[["cooperation","relation"],["trust","trust"]].map(([name,graph])=>name+": "+
    (f.graphs[graph].edges.filter(r=>scope.has(r.source)||scope.has(r.target)).map(r=>r.source+(name==="trust"?" → ":" / ")+r.target+" ("+r.strength+")").join(", ")||"None")).join(" · ");
  const agreements=f.organization_network.agreements.filter(a=>pair.includes(a.source)&&pair.includes(a.target));
  const agreementRows=agreements.map(a=>{
   const old=previousAgreements.get(a.offer_record_id),delta=change?a.resource_transferred-(old?.resource_transferred??0):0;
   return a.offer_record_id+" · "+a.source+" → "+a.target+" · "+a.status+
    " · Requested "+a.resource_units+" · Settled "+a.resource_transferred+" · New transfer "+delta+
    (a.acceptance_record_id?" · Acceptance "+a.acceptance_record_id:"")+
    (a.ended_tick===null?"":" · End T"+a.ended_tick);
  });
  const otherAffiliations=f.organization_network.memberships.filter(m=>scope.has(m.person)&&!pair.includes(m.organization));
  const otherMemberships=change?.organization_membership_changes.filter(m=>scope.has(m.person)&&!pair.includes(m.organization))??[];
  const otherFormations=change?.organization_formations.filter(r=>!pair.includes(r.organization)&&r.founders.some(a=>scope.has(a)))??[];
  const otherExposures=(change?.norm_organization_diffusion_changes??[]).flatMap(row=>
   row.membership_exposure.filter(e=>scope.has(e.person)&&!pair.includes(e.organization)).map(e=>
    ({norm:row.norm.record_id,person:e.person,organization:e.organization,receipt:e.receipt})));
  const otherContext="Current other affiliations: "+(otherAffiliations.map(m=>m.person+" / "+m.organization).join(", ")||"None")+
   " · Changes: "+JSON.stringify(otherMemberships)+" · Actual formations: "+
   JSON.stringify(otherFormations.map(r=>({organization:r.organization,founders:r.founders,proposal:r.proposal_record_id})))+
   " · Prior norm receipts at joining: "+JSON.stringify(otherExposures);
  const pairNormChanges=(change?.norm_organization_diffusion_changes??[]).flatMap((r,i)=>{
   const organizations=pair.map(id=>({organization:id,
    before:r.before?.organizations.find(o=>o.organization===id)??null,
    after:r.after.organizations.find(o=>o.organization===id)??null}));
   const deliveries=r.deliveries.filter(d=>d.cross_organization_pairs.some(p=>JSON.stringify([...p].sort())===key));
   const exposures=r.membership_exposure.filter(e=>pair.includes(e.organization));
   if(!deliveries.length&&!exposures.length&&!organizations.some(o=>JSON.stringify(o.before)!==JSON.stringify(o.after)))return [];
   return [{transition_index:i,norm:r.norm,organizations,deliveries,membership_exposure:exposures}];
  });
  const evolution=change?.actor_evolution.filter(s=>scope.has(s.actor))??[];
  const memberships=change?.organization_membership_changes.filter(m=>pair.includes(m.organization))??[];
  const activities=change?.organization_activity_feedback.filter(a=>pair.some(id=>a.execution.organizations.includes(id)))??[];
  const memberActions=new Map([...scope].sort().map(a=>[a,{ballots:[],credits:[],participation:[]}]));
  const governance=pair.map(id=>{
   const g=f.collectives.find(g=>g.proposal_record_id===id),old=f.tick===start?null:frames[f.tick-minimum-1].collectives.find(g=>g.proposal_record_id===id);
   const motionChanges=old?g.motions.filter(m=>JSON.stringify(m)!==JSON.stringify(old.motions.find(p=>p.motion_record_id===m.motion_record_id))).map(m=>{
    const prior=old.motions.find(p=>p.motion_record_id===m.motion_record_id);
    const credit=m.credited_units-(prior?.credited_units??0);
    const votes=f.events.filter(e=>e.kind==="collective.vote.observed"&&e.payload.motion_record_id===m.motion_record_id);
    for(const vote of votes)if(memberActions.has(vote.payload.actor))
     memberActions.get(vote.payload.actor).ballots.push({organization:id,record_id:vote.record_id,...vote.payload});
    if(credit>0)for(const [a,v] of Object.entries(m.votes))if(v.resource_units>0&&memberActions.has(a))
     memberActions.get(a).credits.push({organization:id,motion_record_id:m.motion_record_id,vote_record_id:v.vote_record_id,resource_units:v.resource_units});
    return m.motion_record_id+" · "+m.kind+" · "+JSON.stringify(m.terms)+" · "+(prior?.status??"new")+" → "+m.status+
     " · Votes: "+JSON.stringify(votes.map(e=>({actor:e.payload.actor,approve:e.payload.approve,pledge:e.payload.resource_units,record_id:e.record_id})))+
     " · Credited units: "+credit+(credit>0?" · Credited votes: "+JSON.stringify(Object.entries(m.votes).filter(([a,v])=>v.resource_units>0)):"");
   }):[];
   return g.name+" ("+id+") · Balance "+g.treasury.balance+" · Contributed "+g.treasury.contributed+
    " · Reserved "+g.treasury.reserved+" · Spent "+g.treasury.spent+" · "+motionChanges.join(" / ");
  });
  if(change){
   const executions=new Map(change.organization_activity_feedback.filter(r=>r.phase==="execution").map(r=>[r.execution.activity,r.execution]));
   const offers=new Map(f.institutional.map(a=>[a.activity,a]));
   for(const event of f.events)if(event.kind==="participation.observed"&&memberActions.has(event.payload.actor)){
    const p=event.payload,offer=offers.get(p.activity),execution=executions.get(p.activity);
    memberActions.get(p.actor).participation.push({activity:p.activity,organizer:offer.organizer,activity_type:offer.activity_type,
     opportunity_record_id:offer.evidence_record_id,attendance_record_id:event.record_id,status:p.status,
     resource_used_for_attendance:p.status==="attended"?offer.resource_per_attendee:0,
     organizations:execution?.organizations??[],authority_record_id:execution?.authority_record_id??null,
     execution_record_id:execution?.execution_record_id??null});
   }
  }
  const affiliations=(observation,a)=>observation.organization_network.memberships.filter(m=>m.person===a).map(m=>m.organization).sort();
  const memberCommitments=[...memberActions].map(([a,actions])=>{
   const prior=change?affiliations(frames[f.tick-minimum-1],a).join(", ")||"None":"Baseline";
   return a+(active.has(a)?"":" (not active)")+" · Affiliations "+prior+" → "+(affiliations(f,a).join(", ")||"None")+
    " · Pair ballots: "+JSON.stringify(actions.ballots)+" · Credited pledges: "+JSON.stringify(actions.credits)+
    " · All observed invitations and attendance: "+JSON.stringify(actions.participation);
  }).join(" / ");
  const network=f.organization_network;
  const formal={stances:network.stances.filter(r=>pair.includes(r.source)&&pair.includes(r.target)),
   alliances:network.alliances.filter(r=>pair.every(id=>r.parties.includes(id))),
   joint_activities:network.joint_activities.filter(r=>pair.every(id=>Object.hasOwn(r.allocations,id))),
   resource_flows:network.resource_flows.filter(r=>pair.includes(r.source)&&pair.includes(r.target))};
  const currentFormal=new Map(),formalChanges=[];
  const ids={stances:"declaration_record_id",alliances:"offer_record_id",joint_activities:"offer_record_id"};
  for(const [kind,rows] of Object.entries(formal))for(const row of rows){
   const identity=JSON.stringify([kind,...(ids[kind]?[row[ids[kind]]]:[row.source,row.target])]);
   currentFormal.set(identity,row);
   const old=previousFormal.get(identity);
   if(change&&JSON.stringify(old)!==JSON.stringify(row))formalChanges.push({kind,identity,before:old??null,after:row});
  }
  previousFormal=currentFormal;
  const structure=Object.fromEntries(Object.entries(f.phenomena.state.organization_structure).map(([layer,s])=>{
   const components=s.components.filter(r=>r.members.some(id=>pair.includes(id)));
   const connectivity=groups.some(g=>g.status!=="formed")?"inactive":
    components.some(r=>r.ties.some(t=>JSON.stringify(t)===key))?"direct":
    components.some(r=>pair.every(id=>r.members.includes(id)))?"indirect":"disconnected";
   const previous=previousConnectivity.get(layer);
   previousConnectivity.set(layer,connectivity);
   const indices=(change?.organization_structure_changes??[]).flatMap((r,i)=>
    r.layer===layer&&[...r.before,...r.after].some(c=>c.members.some(id=>pair.includes(id)))?[i]:[]);
   return [layer,{components,isolated_organizations:s.isolated_organizations.filter(id=>pair.includes(id)),
    connectivity,connectivity_change:!change||previous===connectivity?null:{before:previous,after:connectivity},
    structure_transition_indices:indices}];
  }));
  const formalContext="Stances: "+JSON.stringify(formal.stances)+" · Alliances: "+JSON.stringify(formal.alliances)+
   " · Joint authorizations, reservations and actual charges: "+JSON.stringify(formal.joint_activities)+
   " · Cumulative settled transfers: "+JSON.stringify(formal.resource_flows)+
   " · Observed changes: "+JSON.stringify(formalChanges)+" · Independent network projections (direct, indirect, disconnected, inactive): "+JSON.stringify(structure);
  const shared=groups[0].members.filter(a=>groups[1].members.includes(a));
  const leftOnly=groups[0].members.filter(a=>!groups[1].members.includes(a));
  const rightOnly=groups[1].members.filter(a=>!groups[0].members.includes(a));
  const roster="Shared: "+(shared.join(", ")||"None")+" · Left only: "+(leftOnly.join(", ")||"None")+" · Right only: "+(rightOnly.join(", ")||"None");
  tableRow(body,["T"+f.tick,groups.map(g=>g.name+" ("+g.id+" · "+g.status+"): "+(g.members.join(", ")||"None")+
   " · Former members of this organization: "+(g.former.join(", ")||"None")+
   " · Proposed by "+g.proposer+" · Formed T"+g.formed+" · Closed "+(g.closed===null?"—":"T"+g.closed)+
   " · Consents: "+JSON.stringify(g.consents)+" · Constitution "+g.constitution+" · "+g.charter+" · "+g.rule+
   " · Versions: "+JSON.stringify(g.versions)+" · Norm authority: "+
   (g.authorities.map(r=>r.norm.record_id+" / "+r.motion_record_id+" / "+r.status+(r.governing?" (governing)":" (not governing)")).join(", ")||"None")).join(" / ")+" · "+roster,
   layers+(pairChange?" · Changed: "+pairChange.changed_layers.join(", "):f.tick===start?" · Baseline":" · No pair-layer change"),
   connectionChanges.length?JSON.stringify(connectionChanges):f.tick===start?"Baseline":"No changed personal pair context",
   (personal||"No active historical members")+" · Actual member ties: "+memberTies+" · Member changes: "+JSON.stringify(evolution)+
   " · Affiliation changes: "+JSON.stringify(memberships),otherContext,
   pairNormChanges.length?JSON.stringify(pairNormChanges):f.tick===start?"Baseline":"No observed pair norm changes",
   governance.join(" / ")+" · Agreements: "+(agreementRows.join(" / ")||"None")+" · Activities: "+activities.map(a=>a.execution.activity_type+" ("+a.phase+") · "+
    a.execution.organizations.join(", ")+" · "+a.execution.status+" · attended "+a.execution.attended.join(", ")+
    " · spent "+a.execution.resource_used+" · "+a.execution.execution_record_id).join(" / "),
   memberCommitments||"No observed members",formalContext]);
  previousAgreements=new Map(agreements.map(a=>[a.offer_record_id,a]));
 }
 $("organization-sequence-status").textContent="T"+start+"–T"+end+" · "+interval.length+" committed observations · No causal attribution";
 const item=select.selectedIndex, query=new URLSearchParams({tick:String(end),kind:"organization_sequence",index:String(item),anchor:frame.journal_hash,start_tick:String(start)});
 link.href="/case?"+query;link.hidden=!live;
 command.textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+end+
  " --kind organization_sequence --index "+item+" --start-tick "+start+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
function showNormSequence(frame){
 const input=$("norm-sequence-start"),select=$("norm-sequence-root"),body=$("norm-sequence-steps"),
  link=$("norm-sequence-link"),command=$("norm-sequence-command"),status=$("norm-sequence-status");
 const minimum=frames[0].tick,end=frame.tick;
 input.min=minimum;input.max=Math.max(minimum,end-2);input.disabled=end-minimum<2;
 let start=Number(input.value);
 if(!Number.isInteger(start)||start<minimum||start>Number(input.max)){start=minimum;input.value=String(start)}
 const roots=f=>f.phenomena.state.information_profiles.filter(p=>["norm_proposal","norm_alternative"].includes(p.root_act));
 const choices=roots(frame).sort((a,b)=>a.information_record_id<b.information_record_id?-1:a.information_record_id>b.information_record_id?1:0);
 const prior=select.value;select.replaceChildren();
 for(const p of choices){
  const option=document.createElement("option");option.value=p.information_record_id;
  option.textContent=p.root_act.replaceAll("_"," ")+" by "+p.root_sender+" · T"+p.root_tick+" · "+p.information_record_id;
  select.append(option);
 }
 if(Array.from(select.options).some(o=>o.value===prior))select.value=prior;
 body.replaceChildren();link.hidden=true;command.textContent="";
 select.disabled=!choices.length||end-start<2;
 if(select.disabled){status.textContent="Select an end tick with a delivered norm and at least two rounds after the baseline.";return}
 const key=select.value;
 for(const f of frames.slice(start-minimum,index+1)){
  const p=roots(f).find(r=>r.information_record_id===key);
  if(!p){tableRow(body,["T"+f.tick,"Not yet observed","—","—","—","—"]);continue}
  const state=f.phenomena.state,scope=p.scopes.find(s=>s.scope==="society"),change=f.tick===start?null:f.phenomena.transitions;
  const institutions=state.norm_institutionalizations.filter(r=>r.norm.record_id===key);
  const name=id=>f.organization_network.nodes.find(n=>n.id===id)?.name??id;
  let communication="Baseline state";
  if(change){
   const direct=f.speech_acts.filter(m=>m.speech_act_record_id===key).map(m=>m.sender+" → "+m.target+" (proposal)");
   const relays=change.information_relays.filter(r=>r.root_speech_act_record_id===key).map(r=>r.path[r.path.length-1].sender+" → "+r.path[r.path.length-1].target+" (forward)");
   const expressions=state.expressed_information_stances.filter(r=>r.information_record_id===key&&r.tick===f.tick).map(r=>r.actor+": "+r.stances.join(" + "));
   const restatements=change.information_restatements.filter(r=>r.source_information_record_id===key).map(r=>r.actor+" (restatement)");
   const alternatives=roots(f).filter(r=>r.alternative_to===key&&r.root_tick===f.tick).map(r=>r.root_sender+" (alternative proposal)");
   const feedback=change.norm_conduct_feedback.filter(r=>r.report.norm.record_id===key&&["report","feedback"].includes(r.phase)).map(r=>r.phase==="report"?r.report.message.sender+" ("+r.report.message.act+")":r.feedback.sender+" ("+r.feedback.act+" on conduct)");
   communication=[...direct,...relays,...expressions,...restatements,...alternatives,...feedback].join(" · ")||"No new norm communication";
  }
  const phases=(change?.norm_institutionalization_changes??[]).filter(r=>r.norm.record_id===key).map(r=>name(r.after.organization)+": "+r.phase.replaceAll("_"," "));
  const authorities=institutions.map(r=>name(r.organization)+" · "+r.status+(r.governing?" (governing)":" (not governing)")+" · "+r.motion_record_id);
  const linked=state.norm_alternatives.filter(r=>r.original.record_id===key||r.alternative.record_id===key).map(r=>{
   const ids=[r.original.record_id,r.alternative.record_id];
   const positions=r.positions.map(v=>v.actor+": "+v.original+" / "+v.alternative).join(", ");
   const authorities=state.norm_institutionalizations.filter(v=>ids.includes(v.norm.record_id)).map(v=>
    v.norm.record_id+" · "+name(v.organization)+" ("+v.organization_status+") · "+v.motion_record_id+
    " · "+v.status+(v.governing?" (governing)":" (not governing)"));
   return ids.join(" / ")+" · Positions (original / alternative): "+positions+
    " · Authorities: "+(authorities.join(" / ")||"None");
  });
  const recipients=new Set(p.receptions.map(r=>r.actor));
  const membership=f.organization_network.memberships;
  const people=f.personal.filter(v=>recipients.has(v.actor)).map(v=>{
   const receipt=p.receptions.find(r=>r.actor===v.actor);
   const groups=membership.filter(m=>m.person===v.actor).map(m=>name(m.organization)+" ("+m.organization+")");
   return v.actor+" · receipt "+receipt.speech_act_record_id+" at T"+receipt.tick+
    " · behavior "+v.behavior+" · goal "+v.goal+" · affiliations "+(groups.join(", ")||"None");
  });
  const ties=[["Cooperation","relation"],["Declared trust","trust"]].map(([label,graph])=>
   label+": "+(f.graphs[graph].edges.filter(r=>recipients.has(r.source)||recipients.has(r.target))
    .map(r=>r.source+(graph==="trust"?" → ":" / ")+r.target+" ("+r.strength+")").join(", ")||"None"));
  const diffusion=state.norm_organization_diffusion.find(r=>r.norm.record_id===key);
  const organizations=(diffusion?.organizations??[]).map(r=>{
   const first=r.first_affiliated_delivery;
   return name(r.organization)+" ("+r.organization+" · "+r.organization_status+") · received members "+
    (r.current_received_members.join(", ")||"None")+" · first affiliated delivery "+
    (first?first.sender+" → "+first.target+" T"+first.tick+" "+first.speech_act_record_id:"None observed")+
    " · expressions "+(r.current_expression_groups===null?"No active scope":JSON.stringify(r.current_expression_groups))+
    " · motions "+(r.motions.map(m=>m.motion_record_id+" "+m.status+(m.governing?" (governing)":" (not governing)")).join(", ")||"None");
  });
  const context=[people.join(" / ")||"No observed active recipients",...ties,
   organizations.join(" / ")||"No observed organization diffusion context"].join(" · ");
  tableRow(body,["T"+f.tick,"Received: "+(p.receptions.map(r=>r.actor).join(", ")||"None")+" · "+
   Object.entries(scope.groups).map(([k,v])=>k.replaceAll("_"," ")+": "+(v.join(", ")||"None")).join(" · "),
   communication,[...authorities,...phases].join(" · ")||"No norm-linked authority",linked.join(" / ")||"No directly linked alternative",context]);
 }
 status.textContent="T"+start+"–T"+end+" · "+(end-start+1)+" committed observations · Silence is not expiration";
 const item=select.selectedIndex,query=new URLSearchParams({tick:String(end),kind:"norm_sequence",index:String(item),anchor:frame.journal_hash,start_tick:String(start)});
 link.href="/case?"+query;link.hidden=!live;
 command.textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+end+
  " --kind norm_sequence --index "+item+" --start-tick "+start+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
function showCrossLayerSequence(frame){
 const input=$("cross-sequence-start"),select=$("cross-sequence-seed"),body=$("cross-sequence-steps"),
  link=$("cross-sequence-link"),command=$("cross-sequence-command"),status=$("cross-sequence-status");
 const minimum=frames[0].tick,end=frame.tick;
 input.min=minimum;input.max=Math.max(minimum,end-2);input.disabled=end-minimum<2;
 let start=Number(input.value);
 if(!Number.isInteger(start)||start<minimum||start>Number(input.max)){start=minimum;input.value=String(start)}
 const interval=frames.slice(start-minimum,index+1), prior=select.value;
 const seeds=interval.slice(1,-1).flatMap(f=>f.phenomena.transitions.cross_layer_evolution.map((s,i)=>({s,i,f})));
 select.replaceChildren();
 for(const {s,i} of seeds){
  const option=document.createElement("option");option.value=s.tick+":"+i;
  option.textContent="T"+s.tick+" · "+s.relationship.layer+" · "+s.actors.join(" / ");select.append(option);
 }
 if(Array.from(select.options).some(o=>o.value===prior))select.value=prior;
 body.replaceChildren();link.hidden=true;command.textContent="";
 select.disabled=!seeds.length||end-start<2;
 if(select.disabled){status.textContent="Select an interval containing a cross-layer change followed by a committed round.";return}
 const {s:seed,f:origin}=seeds[select.selectedIndex],focus=seed.relationship;
 const actors=new Set(seed.actors),organizations=new Set(seed.organizations),norms=new Set(seed.norm_record_ids);
 const executionIds=new Set(seed.transition_indices.organization_activity_feedback.map(i=>
  origin.phenomena.transitions.organization_activity_feedback[i].execution.execution_record_id));
 const same=(r,layer)=>layer===focus.layer&&(layer==="cooperation"?
  actors.has(r.source)&&actors.has(r.target):r.source===focus.source&&r.target===focus.target);
 for(const f of interval){
  const state=f.phenomena.state,change=f.tick===start?null:f.phenomena.transitions;
  const personal=f.personal.filter(p=>actors.has(p.actor));
  const tie=f.graphs[focus.layer==="cooperation"?"relation":"trust"].edges.find(r=>same(r,focus.layer));
  const tieLabel=personal.length!==actors.size?"Endpoint absent":tie?"Strength "+tie.strength:"No positive tie";
  const group=f.collectives.filter(g=>organizations.has(g.proposal_record_id));
  const memberships=f.organization_network.memberships.filter(m=>actors.has(m.person));
  const components=state.organization_structure.member_cooperation.components.filter(c=>c.members.some(id=>organizations.has(id)));
  const authority=state.norm_institutionalizations.filter(r=>organizations.has(r.organization)&&norms.has(r.norm.record_id));
  const actorChanges=(change?.actor_evolution??[]).filter(r=>actors.has(r.actor)).map(r=>({actor:r.actor,personal:r.personal_changes,stances:r.stance_changes,membership:r.membership_changes}));
  const relationshipChanges=(change?.relationship_changes??[]).filter(r=>same(r,r.layer));
  const incident=(change?.relationship_changes??[]).filter(r=>(actors.has(r.source)||actors.has(r.target))&&!same(r,r.layer));
  const structures=(change?.organization_structure_changes??[]).filter(r=>r.layer==="member_cooperation"&&focus.layer==="cooperation"&&r.pair_changes.some(p=>p.relationship_changes.some(e=>same(e,e.layer))));
  const activity=(change?.organization_activity_feedback??[]).filter(r=>executionIds.has(r.execution.execution_record_id));
  tableRow(body,["T"+f.tick+(f.tick===start?" · baseline":f.tick===seed.tick?" · seed":f.tick>seed.tick?" · follow-up":""),
   personal.map(p=>p.actor+": "+p.behavior+" · "+p.goal).join(" / ")+" · "+tieLabel,
   group.map(g=>g.name+" ("+g.status+") · "+g.members.join(", ")+" · "+g.constitution_record_id).join(" / ")+
    " · Affiliations: "+JSON.stringify(memberships)+" · Components: "+JSON.stringify(components.map(c=>c.members))+
    " · Norm authority: "+authority.map(r=>r.motion_record_id+": "+r.status+(r.governing?" (governing)":"")).join(", "),
   change?JSON.stringify({actorChanges,relationshipChanges,otherIncidentChanges:incident,structures:structures.map(r=>r.kind),linkedActivity:activity.map(r=>r.phase)}):"Baseline state"]);
 }
 status.textContent="T"+start+"–T"+end+" · seed T"+seed.tick+" · "+(end-seed.tick)+" subsequent committed rounds · no causal attribution";
 const item=select.selectedIndex,query=new URLSearchParams({tick:String(end),kind:"cross_layer_sequence",index:String(item),anchor:frame.journal_hash,start_tick:String(start)});
 link.href="/case?"+query;link.hidden=!live;
 command.textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+end+
  " --kind cross_layer_sequence --index "+item+" --start-tick "+start+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
function showStructureSequence(frame){
 const input=$("structure-sequence-start"),select=$("structure-sequence-seed"),body=$("structure-sequence-steps"),
  link=$("structure-sequence-link"),command=$("structure-sequence-command"),status=$("structure-sequence-status");
 const minimum=frames[0].tick,end=frame.tick;
 input.min=minimum;input.max=Math.max(minimum,end-2);input.disabled=end-minimum<2;
 let start=Number(input.value);
 if(!Number.isInteger(start)||start<minimum||start>Number(input.max)){start=minimum;input.value=String(start)}
 const interval=frames.slice(start-minimum,index+1),prior=select.value;
 const kinds=["cooperation_circle_changes","organization_structure_changes"];
 const seeds=interval.slice(1,-1).flatMap(f=>kinds.flatMap(kind=>
  f.phenomena.transitions[kind].map((row,i)=>({f,kind,row,i})).filter(s=>s.row.after.length)));
 select.replaceChildren();
 for(const s of seeds){
  const option=document.createElement("option");option.value=s.f.tick+":"+s.kind+":"+s.i;
  option.textContent="T"+s.f.tick+" · "+(s.row.layer??"personal cooperation circle").replaceAll("_"," ")+" · "+s.row.kind+" · "+s.row.after.map(r=>r.members.join(", ")).join(" / ");
  select.append(option);
 }
 if(Array.from(select.options).some(o=>o.value===prior))select.value=prior;
 body.replaceChildren();link.hidden=true;command.textContent="";
 select.disabled=!seeds.length||end-start<2;
 if(select.disabled){status.textContent="Select an interval containing a structural seed and a later committed round.";return}
 const seed=seeds[select.selectedIndex],layer=seed.row.layer??null,origin=seed.f.tick;
 const roster=r=>JSON.stringify(r.members),members=rows=>rows.flatMap(r=>r.members);
 const seedVertices=new Set(members([...seed.row.before,...seed.row.after]));
 const tracked=new Set(),seen=new Set(),peopleSeen=new Set();
 let ended=null;
 for(const f of interval){
  const state=f.phenomena.state,change=f.tick===start?null:f.phenomena.transitions;
  const rows=layer===null?state.cooperation_circles:state.organization_structure[layer].components;
  const selected=[];
  if(f.tick===origin){
   selected.push(seed.row);for(const row of seed.row.after)tracked.add(roster(row));
  }else if(f.tick>origin&&tracked.size){
   const previous=new Set(tracked);
   for(const row of change[seed.kind]){
    if(layer!==null&&row.layer!==layer)continue;
    if(!row.before.some(b=>previous.has(roster(b))))continue;
    selected.push(row);for(const b of row.before)tracked.delete(roster(b));
    for(const a of row.after)tracked.add(roster(a));
   }
   if(!tracked.size)ended=f.tick;
  }
  const blocks=rows.filter(r=>tracked.has(roster(r)));
  if(f.tick>=origin){
   for(const v of members(blocks))seen.add(v);
   for(const row of selected)for(const v of members([...row.before,...row.after]))seen.add(v);
  }
  const scope=f.tick<origin?seedVertices:seen;
  const groups=layer===null?[]:f.collectives.filter(g=>scope.has(g.proposal_record_id));
  const people=layer===null?new Set(scope):new Set(groups.flatMap(g=>g.members));
  if(f.tick>=origin&&(ended===null||f.tick===ended))for(const a of people)peopleSeen.add(a);
  const cohort=f.tick<origin?people:peopleSeen;
  const personChanges=(change?.actor_evolution??[]).filter(r=>cohort.has(r.actor)).map(r=>({actor:r.actor,personal:r.personal_changes,stances:r.stance_changes}));
  const phase=f.tick===start?"Baseline":f.tick<origin?"Before seed":f.tick===origin?"Seed":
   ended===f.tick?"Disappeared":ended!==null?"After disappearance":selected.length?"Changed":"Unchanged";
  tableRow(body,["T"+f.tick+" · "+phase,blocks.map(b=>b.members.join(", ")+" ("+b.ties.length+" ties)").join(" / ")||"None",
   selected.map(r=>r.kind).join(", ")||"No tracked structural transition",
   f.personal.filter(p=>cohort.has(p.actor)).map(p=>p.actor+": "+p.behavior+" · "+p.goal).join(" / ")+
    " · Member changes: "+JSON.stringify(personChanges)]);
 }
 status.textContent="T"+start+"–T"+end+" · seed T"+origin+(ended===null?" · tracked structures remain":" · ended T"+ended)+" · overlap, not identity";
 const item=select.selectedIndex,query=new URLSearchParams({tick:String(end),kind:"structure_sequence",index:String(item),anchor:frame.journal_hash,start_tick:String(start)});
 link.href="/case?"+query;link.hidden=!live;
 command.textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+end+
  " --kind structure_sequence --index "+item+" --start-tick "+start+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
function showEnvironmentSequence(frame){
 const input=$("environment-sequence-start"),select=$("environment-sequence-organizer"),body=$("environment-sequence-steps"),
  link=$("environment-sequence-link"),command=$("environment-sequence-command"),status=$("environment-sequence-status");
 const minimum=frames[0].tick,end=frame.tick;
 input.min=minimum;input.max=Math.max(minimum,end-2);input.disabled=end-minimum<2;
 let start=Number(input.value);
 if(!Number.isInteger(start)||start<minimum||start>Number(input.max)){start=minimum;input.value=String(start)}
 const interval=frames.slice(start-minimum,index+1),prior=select.value;
 const organizers=[...new Set(interval.flatMap(f=>Object.keys(f.environment?.institution_limits??{})))].sort();
 select.replaceChildren();
 for(const name of organizers){const option=document.createElement("option");option.value=name;option.textContent=name;select.append(option)}
 if(organizers.includes(prior))select.value=prior;
 body.replaceChildren();link.hidden=true;command.textContent="";
 select.disabled=!organizers.length||end-start<2;
 if(select.disabled){status.textContent="Select at least two subsequent rounds with an observed external institution.";return}
 const organizer=select.value,cohort=new Set(),organizations=new Set();
 const fields=["resource_limit","capacity_limit"];
 const ties=(f,people)=>new Map([["cooperation","relation"],["trust","trust"]].flatMap(([layer,graph])=>
  f.graphs[graph].edges.filter(e=>people.has(e.source)&&people.has(e.target)).map(e=>
   [JSON.stringify([layer,...(layer==="cooperation"?[e.source,e.target].sort():[e.source,e.target])]),e.strength])));
 const labels=keys=>keys.map(k=>JSON.parse(k).join(" / ")).join(", ")||"None";
 let previous=null,episode=null;
 for(const f of interval){
  const limits=f.environment?.institution_limits[organizer];
  const reduced=limits&&previous&&fields.some(k=>limits[k]<previous.limits[k]);
  if(reduced&&(!episode||episode.restored!==null)){
   episode={baseline:previous,shock:f.tick,restored:null,missing:new Set()};
  }
  let episodeText="No observed contraction in interval";
  if(episode){
   const atBaseline=limits&&fields.every(k=>limits[k]>=episode.baseline.limits[k]);
   if(atBaseline&&episode.restored===null)episode.restored=f.tick;
   const active=new Set(f.personal.map(p=>p.actor));
   const current=ties(f,episode.baseline.people),original=episode.baseline.ties;
   const comparable=k=>JSON.parse(k).slice(1).every(a=>active.has(a));
   const present=[...original.keys()].filter(k=>comparable(k)&&current.has(k));
   const missing=[...original.keys()].filter(k=>comparable(k)&&!current.has(k));
   const absent=[...original.keys()].filter(k=>!comparable(k));
   const returned=present.filter(k=>episode.missing.has(k));
   const added=[...current.keys()].filter(k=>!original.has(k));
   episodeText="T"+episode.shock+" · baseline T"+episode.baseline.tick+" · "+
    (!limits?"No new limits":atBaseline?"Limits at/above baseline":"Limits below baseline")+
    " · Present: "+labels(present)+" · Missing: "+labels(missing)+
    " · Returned: "+labels(returned)+" · New: "+labels(added)+" · Endpoint absent: "+labels(absent);
   episode.missing=new Set(missing);
  }
  const decision=f.institution_decisions.find(d=>d.organizer===organizer),offer=f.institutional.find(a=>a.organizer===organizer);
  if(offer)for(const a of offer.invited)cohort.add(a);
  for(const m of f.organization_network.memberships)if(cohort.has(m.person))organizations.add(m.organization);
  const others=f.institutional.filter(a=>a.organizer!==organizer&&a.invited.some(p=>cohort.has(p)));
  const groups=f.collectives.filter(g=>organizations.has(g.proposal_record_id));
  const state=f.phenomena.state;
  const activities=[offer,...others].filter(Boolean).map(a=>a.organizer+" · "+a.activity_type+" ("+a.status+") · attendees "+a.attended.join(", ")+" · resources "+a.resource_used+"/"+a.resource_budget);
  tableRow(body,["T"+f.tick,limits?limits.resource_limit+" resource units / "+limits.capacity_limit+" seats · "+f.environment.evidence_record_id:"No recorded limits",
   (decision?decision.action:"No recorded decision")+" · "+(activities.join(" / ")||"No observed opportunities"),
   f.personal.filter(p=>cohort.has(p.actor)).map(p=>p.actor+": "+p.behavior+" · "+p.goal).join(" / ")+
   " · Components: "+JSON.stringify(state.components.filter(g=>g.some(p=>cohort.has(p))))+
   " · Organizations: "+groups.map(g=>g.name+" ("+g.status+") "+g.members.join(", ")+" · balance "+g.treasury.balance).join(" / "),episodeText]);
  if(limits){
   const active=new Set(f.personal.map(p=>p.actor)),people=new Set([...cohort].filter(a=>active.has(a)));
   previous={tick:f.tick,limits,people,ties:ties(f,people)};
  }
 }
 status.textContent="T"+start+"–T"+end+" · "+organizer+" · "+interval.length+" observations · independent opportunities, no causal claim";
 const item=select.selectedIndex,query=new URLSearchParams({tick:String(end),kind:"environment_sequence",index:String(item),anchor:frame.journal_hash,start_tick:String(start)});
 link.href="/case?"+query;link.hidden=!live;
 command.textContent="python -m sociolab society case "+caseJournalPath()+" --tick "+end+
  " --kind environment_sequence --index "+item+" --start-tick "+start+" --anchor "+frame.journal_hash+" > phenomenon.json";
}
function showInstitutions(frame){
 const body=$("institutions");body.replaceChildren();$("public-context").textContent=frame.public_context?"Public context: "+frame.public_context.description+" · "+frame.public_context.evidence_record_id:"No new public context recorded.";
 $("population-transition").textContent=frame.population_transition?"Population boundary: entered "+(frame.population_transition.arrivals.join(", ")||"none")+" · departed "+(frame.population_transition.departures.join(", ")||"none")+" · "+frame.population_transition.evidence_record_ids.join(", "):"";
 $("environment-limits").textContent=frame.environment?"External institution ceilings: "+Object.entries(frame.environment.institution_limits).map(([id,v])=>id+" · "+v.resource_limit+" units / "+v.capacity_limit+" seats").join(" | ")+" · "+frame.environment.evidence_record_id:"No external institution ceilings recorded.";
 for(const p of frame.institutional)tableRow(body,[p.organizer+" / "+p.activity_type,p.status,p.attended.join(", ")+" ("+p.attended.length+"/"+p.invited.length+")",p.capacity,p.resource_used+" / "+p.resource_budget,p.resource_remaining,p.evidence_record_id]);
 for(const d of frame.institution_decisions)if(d.action==="decline")tableRow(body,[d.organizer,"Declined to offer","—","—","—","—",d.evidence_record_id]);
 if(!frame.institution_decisions.length)tableRow(body,["No institutional decision at this tick","—","—","—","—","—","—"]);
}
function involves(event,name,events){
 const payload=event.payload;
 if(["actor","source","target","entity_id"].some(k=>payload[k]===name)||Array.isArray(payload.invited)&&payload.invited.includes(name)||Array.isArray(payload.actors)&&payload.actors.includes(name))return true;
 if(payload.interaction_record_id){const parent=events.find(e=>e.record_id===payload.interaction_record_id);return !!parent&&(parent.payload.actor===name||parent.payload.target===name)}
 return false;
}
function showCollectives(frame){
 const body=$("collectives");body.replaceChildren();
 for(const g of frame.collectives)tableRow(body,[g.name+" / "+g.charter+" / "+g.activity_rule+" (constitution "+g.constitution_record_id+")",g.status,Object.entries(g.consents).map(([a,s])=>a+": "+s).join(", "),g.members.join(", ")||"—","Balance "+g.treasury.balance+" · reserved "+g.treasury.reserved+" · available "+g.treasury.available+" · received "+g.treasury.transferred_in+" · sent "+g.treasury.transferred_out+(g.treasury.frozen?" · frozen":""),g.proposal_record_id+" · "+g.response_records.join(", ")]);
 if(!frame.collectives.length)tableRow(body,["No collective proposals","—","—","—","—","—"]);
 const admissions=$("membership-admissions");admissions.replaceChildren();let admissionCount=0;
 for(const g of frame.collectives)for(const a of g.admission_requests){
  admissionCount++;
  tableRow(admissions,[g.name+" / "+a.candidate,a.kind,a.status,"T"+a.proposed_tick+" / "+(a.resolved_tick===null?"—":"T"+a.resolved_tick),
   [a.record_id,a.constitution_record_id,a.decision_record_id].filter(Boolean).join(" · ")]);
 }
 if(!admissionCount)tableRow(admissions,["No applications or invitations","—","—","—","—"]);
 const strategies=$("organization-strategies");strategies.replaceChildren();
 for(const g of frame.collectives){
  const current=g.strategy_history.at(-1),a=g.strategy_advice;
  const eligible=!!a&&!!a.recommendation&&g.status==="formed"&&a.constitution_record_id===g.constitution_record_id&&JSON.stringify(a.electorate)===JSON.stringify(g.members)&&a.prior_strategy_record_id===(current?.record_id??null);
  tableRow(strategies,[g.name+" / "+g.status,current?current.goal+" / "+current.strategy+" · "+current.rationale:"No adopted strategy",
   a?"T"+a.tick+" · "+(a.recommendation?a.recommendation.goal+" / "+a.recommendation.strategy+" · "+a.recommendation.rationale+(eligible?" · eligible":" · historical"):"abstained"):"No advice",
   g.strategy_history.map(v=>"T"+v.effective_tick+" "+v.goal+" / "+v.strategy).join(" → ")||"—",
   [...g.strategy_history.flatMap(v=>[v.record_id,v.advice_record_id,...v.vote_record_ids]),a?.record_id].filter(Boolean).join(" · ")]);
 }
 if(!frame.collectives.length)tableRow(strategies,["No organizations","—","—","—","—"]);
 const mandates=$("organization-mandates");mandates.replaceChildren();let count=0;
 for(const g of frame.collectives)for(const m of g.motions)if(m.kind==="mandate_grant"){
  count++;const runs=m.delegated_executions??[],terms=m.terms;
  tableRow(mandates,[g.name+" / "+terms.activity_type,m.status+" · "+(m.expires_tick===undefined?"—":"until T"+m.expires_tick)+" · "+terms.strategy_record_id,
   (m.spent_units??0)+" / "+terms.total_budget+" units · "+runs.length+" / "+terms.max_actions+" actions · per activity "+terms.max_activity_budget,
   runs.map(r=>"T"+r.tick+" "+r.attended.length+"/"+r.invited.length+" attended, "+r.resource_used+" units").join(" · ")||"—",
   [m.motion_record_id,m.constitution_record_id,...Object.values(m.votes).map(v=>v.vote_record_id),m.revocation_record_id,...runs.map(r=>r.execution_record_id)].filter(Boolean).join(" · ")]);
 }
 if(!count)tableRow(mandates,["No mandates","—","—","—","—"]);
 const negotiations=$("negotiation-mandates");negotiations.replaceChildren();let n=0;
 const names=new Map(frame.collectives.map(g=>[g.proposal_record_id,g.name]));
 for(const g of frame.collectives)for(const m of g.motions)if(m.kind==="negotiation_grant"){
  n++;const terms=m.terms,runs=m.negotiation_actions??[];
  tableRow(negotiations,[g.name+" → "+terms.counterparties.map(p=>names.get(p)??p).join(", "),
   m.status+" · "+terms.allowed_kinds.join(", ")+" · "+(m.expires_tick===undefined?"—":"until T"+m.expires_tick),
   (m.committed_units??0)+" / "+terms.total_commitment+" committed units · "+runs.length+" / "+terms.max_actions+" actions",
   runs.map(r=>{const v=g.motions.find(x=>x.motion_record_id===r.motion_record_id);return "T"+r.tick+" "+r.kind+" · "+v.status+" · "+r.committed_units+" units"}).join(" | ")||"—",
   [m.motion_record_id,m.constitution_record_id,terms.strategy_record_id,...Object.values(m.votes).map(v=>v.vote_record_id),m.revocation_record_id,...runs.map(r=>r.motion_record_id)].filter(Boolean).join(" · ")]);
 }
 if(!n)tableRow(negotiations,["No negotiation mandates","—","—","—","—"]);
}
function showOrganizations(frame){
 const network=frame.organization_network,root=$("organizations-graph"),body=$("agreements");
 root.replaceChildren();body.replaceChildren();
 const nodes=network.nodes,positions=new Map(),names=new Map(nodes.map(g=>[g.id,g.name]));
 const alliancePositions=new Map(),active=network.alliances.filter(a=>a.status==="active");
 active.forEach((a,i)=>alliancePositions.set(a.offer_record_id,[40+560*(i+.5)/Math.max(1,active.length),38]));
 nodes.forEach((g,i)=>positions.set(g.id,[40+560*(i+.5)/Math.max(1,nodes.length),137]));
 const people=frame.personal.map(p=>p.actor),personPositions=new Map();
 people.forEach((a,i)=>personPositions.set(a,[40+560*(i+.5)/Math.max(1,people.length),250]));
 for(const edge of network.memberships){
  const [x1,y1]=positions.get(edge.organization),[x2,y2]=personPositions.get(edge.person);
  svg(root,"line",{x1,y1,x2,y2,stroke:"#8ca9c0","stroke-dasharray":"4 4",opacity:.55});
 }
 for(const edge of network.edges){
  const [x1,y1]=positions.get(edge.source),[x2,y2]=positions.get(edge.target);
  const line=svg(root,"line",{x1,y1,x2,y2,stroke:"#67d3a4","stroke-width":3});
  svg(line,"title",{},edge.offer_record_id+" · "+edge.acceptance_record_id);
 }
 const defs=svg(root,"defs");
 for(const [relation,color] of [["competition","#e2b477"],["conflict","#ee8585"]]){
  const marker=svg(defs,"marker",{id:"organization-"+relation,markerWidth:8,markerHeight:8,refX:7,refY:3,orient:"auto"});
  svg(marker,"path",{d:"M0 0 L7 3 L0 6 Z",fill:color});
 }
 for(const edge of network.stance_edges){
  const [x1,y1]=positions.get(edge.source),[x2,y2]=positions.get(edge.target),color=edge.relation==="competition"?"#e2b477":"#ee8585",bend=edge.relation==="competition"?25:45;
  const direction=Math.sign(x2-x1);
  const line=svg(root,"path",{d:"M"+(x1+direction*10)+" "+y1+" Q"+((x1+x2)/2)+" "+(y1-bend)+" "+(x2-direction*12)+" "+y2,fill:"none",stroke:color,"stroke-width":2,"marker-end":"url(#organization-"+edge.relation+")"});
  svg(line,"title",{},edge.relation+" · "+edge.declaration_record_id);
 }
 for(const edge of network.alliance_memberships){
  const [x1,y1]=alliancePositions.get(edge.alliance),[x2,y2]=positions.get(edge.organization);
  svg(root,"line",{x1,y1,x2,y2,stroke:"#bb9af7","stroke-width":2,opacity:.75});
 }
 for(const a of active){const [x,y]=alliancePositions.get(a.offer_record_id);svg(root,"polygon",{points:[(x)+","+(y-8),(x+8)+","+y,x+","+(y+8),(x-8)+","+y].join(" "),fill:"#bb9af7"});text(root,x,y-13,a.purpose,{"text-anchor":"middle","font-size":11});}
 for(const g of nodes){const [x,y]=positions.get(g.id);svg(root,"rect",{x:x-10,y:y-10,width:20,height:20,rx:4,fill:g.status==="formed"?"#67d3a4":"#87929f"});text(root,x,y-18,g.name,{"text-anchor":"middle","font-size":11});}
 for(const a of people){const [x,y]=personPositions.get(a);svg(root,"circle",{cx:x,cy:y,r:8,fill:"#69b3ed"});text(root,x,y+22,a,{"text-anchor":"middle","font-size":11});}
 for(const a of network.agreements)tableRow(body,[(names.get(a.source)||a.source)+" → "+(names.get(a.target)||a.target)+" / "+a.purpose,a.status,a.resource_transferred+" / "+a.resource_units,(a.activated_tick===null?"—":"T"+a.activated_tick)+" / "+(a.ended_tick===null?"—":"T"+a.ended_tick),[a.offer_record_id,a.acceptance_record_id,...a.termination_record_ids].filter(Boolean).join(" · ")]);
 if(!network.agreements.length)tableRow(body,["No agreements","—","—","—","—"]);
 const stances=$("organization-stances"),alliances=$("organization-alliances"),flows=$("organization-flows"),name=id=>names.get(id)||id;
 stances.replaceChildren();alliances.replaceChildren();flows.replaceChildren();
 for(const a of network.stances)tableRow(stances,[name(a.source)+" → "+name(a.target)+" / "+a.purpose,a.relation,a.status,[a.declaration_record_id,a.termination_record_id].filter(Boolean).join(" · ")]);
 if(!network.stances.length)tableRow(stances,["No declared stances","—","—","—"]);
 for(const a of network.alliances)tableRow(alliances,[a.purpose+" / "+a.parties.map(name).join(", "),a.status,Object.keys(a.authorizations).map(name).join(", ")+" / "+a.members.map(name).join(", "),a.departures.map(d=>name(d.organization)+" T"+d.tick+" "+d.reason).join(", ")||"—",[a.offer_record_id,...Object.values(a.authorizations).map(v=>v.motion_record_id),...a.decision_record_ids,...a.departures.flatMap(d=>[d.motion_record_id,...d.evidence_record_ids])].filter(Boolean).join(" · ")]);
 if(!network.alliances.length)tableRow(alliances,["No alliances","—","—","—","—"]);
 for(const flow of network.resource_flows)tableRow(flows,[name(flow.source)+" → "+name(flow.target),flow.units,[...flow.offer_record_ids,...flow.acceptance_record_ids].join(" · ")]);
 if(!network.resource_flows.length)tableRow(flows,["No settled resource flows","—","—"]);
 const joint=$("joint-activities");joint.replaceChildren();
 for(const a of network.joint_activities){
  const allocations=Object.entries(a.allocations).map(([p,v])=>name(p)+": "+v+" / "+(a.charges[p]??"—")).join(", ");
  tableRow(joint,[a.activity_type+" / "+Object.keys(a.allocations).map(name).join(", "),
   a.status+" / "+Object.keys(a.authorizations).map(name).join(", "),allocations,
   a.executed_tick===null?"—":a.attended.length+" / "+a.invited.length+" · "+a.attended.join(", "),
   [a.relation_record_id,a.offer_record_id,...Object.values(a.authorizations).map(v=>v.motion_record_id),...a.decision_record_ids,a.execution_record_id].filter(Boolean).join(" · ")]);
 }
 if(!network.joint_activities.length)tableRow(joint,["No joint activities","—","—","—","—"]);
}
function showGovernance(frame){
 const body=$("governance");body.replaceChildren();let count=0;
 for(const g of frame.collectives)for(const m of g.motions){count++;const votes=m.authority?"Delegated · "+m.authority.mandate_record_id:m.electorate.map(a=>a+": "+(m.votes[a]?(m.votes[a].approve?"approve "+m.votes[a].resource_units:"reject"):"pending")).join(", ");tableRow(body,[g.name+" / "+(m.kind==="activity"?m.terms.activity_type:m.kind==="constitution"?"constitution: "+m.terms.charter+" / "+m.terms.activity_rule+" / Norm source: "+(m.terms.norm_reference_record_id??"Independent"):m.kind+": "+(m.terms.candidate??m.terms.application_record_id??m.terms.goal??m.terms.activity_type??m.terms.purpose??m.terms.offer_record_id??m.terms.declaration_record_id??m.terms.mandate_record_id))+" / "+(m.authority?"delegated":m.approval_rule),m.status,votes,m.kind==="activity"?m.terms.resource_budget+" / "+m.credited_units+" / "+(m.resource_used??"—"):"—",(m.kind==="constitution"||m.kind==="strategy")?(m.approved_tick===null?"—":"adopted T"+m.approved_tick):(m.activity??"—"),m.motion_record_id+" · "+m.constitution_record_id+" · "+Object.values(m.votes).map(v=>v.vote_record_id).join(", ")+" · "+(m.authority?.decision_record_id??m.execution_record_id??"—")]);}
 if(!count)tableRow(body,["No collective motions","—","—","—","—","—"]);
}
function showDialogue(frame){
 const body=$("dialogue");body.replaceChildren();
 for(const m of frame.speech_acts)tableRow(body,[m.sender+" → "+m.target,m.act,m.topic??"—",m.reference_record_id??"—",m.speech_act_record_id]);
 if(!frame.speech_acts.length)tableRow(body,["—","No delivered speech acts","—","—","—"]);
}
function showEvents(frame){
 const body=$("events");body.replaceChildren();
 const selected=frame.events.filter(e=>filter.value==="all"||involves(e,actor.value,frame.events));
 for(const e of selected)tableRow(body,[e.receipt+" / "+e.record_id,e.kind,JSON.stringify(e.payload),e.evidence_ref]);
 if(!selected.length)tableRow(body,["—","No matching event","—","—"]);
}
function showDivergence(){
 const selected=Number($("divergence-pair").value),at=data.divergence.aligned[index],
  pair=at.pairs[selected],first=data.divergence.first_observed_differences[selected];
 $("divergence-first").textContent="First observed differences: "+
  (Object.entries(first.elapsed_by_domain).map(([k,t])=>k.replaceAll("_"," ")+": elapsed "+t).join(" · ")||"None in comparable domains")+
  " · Common actors at this tick: "+(pair.comparable_actors.join(", ")||"None");
 const body=$("divergence-rows");body.replaceChildren();
 for(const [name,value] of Object.entries(pair.differences)){
  const label=name.replaceAll("_"," ");
  if(value===null||(Array.isArray(value)&&!value.length)){tableRow(body,[label,"No observed difference in compared scope"]);continue}
  tableRow(body,[label,JSON.stringify(value)]);
 }
 const local=$("divergence-local");local.replaceChildren();
 for(const row of at.branch_local_observations)tableRow(local,[row.run_id,
  "Actors: "+JSON.stringify(row.actors)+" · Organizations: "+JSON.stringify(row.organizations)+
  " · Norms: "+JSON.stringify(row.norms)+" · Execution evidence: "+JSON.stringify(row.organization_execution_refs)+" · "+row.anchor]);
}
function drawScenarios(){
 const grid=$("scenario-grid");grid.replaceChildren();
 for(const [i,scenario] of data.scenarios.entries()){
  const f=scenario.frames[index],state=f.phenomena.state,g=f.graphs[layer.value],p=f.personal.find(p=>p.actor===actor.value);
  const card=document.createElement("section");card.className="scenario-card";
  const title=document.createElement("h3");title.textContent=scenario.run_id;
  const description=document.createElement("p");description.textContent=scenario.description;
  const network=document.createElementNS(ns,"svg");network.setAttribute("viewBox","0 0 640 430");network.setAttribute("role","img");network.setAttribute("aria-label","Observed network for "+scenario.run_id);
  card.append(title,description,network);grid.append(card);drawNetwork(network,f,"scenario-arrow-"+i);
  const summary=document.createElement("p");summary.textContent="Edges "+g.edges.length+" · components "+state.components.length+" · "+(p?actor.value+" behavior "+p.behavior+" · degree "+p.cooperation_degree:actor.value+" not present");card.append(summary);
  const distribution=document.createElement("p");distribution.textContent="Behavior distribution: "+state.behavior_distribution.map(b=>b.level+": "+b.count).join(" · ");card.append(distribution);
  const institutions=document.createElement("p");institutions.textContent=[...f.institutional.map(a=>a.organizer+": "+a.attended.length+" attending, "+a.resource_used+"/"+a.resource_budget+" resource units"),...f.institution_decisions.filter(a=>a.action==="decline").map(a=>a.organizer+": declined")].join(" · ")||"No institutional decisions";card.append(institutions);
  const hash=document.createElement("p");hash.className="muted";hash.textContent="T"+f.tick+" · "+f.journal_hash;card.append(hash);
 }
}
function render(){syncActors();const f=frames[index];tick.value=index;$("tick-label").textContent=comparison?"Elapsed "+index+" / "+data.rounds+" · T"+f.tick:"T"+f.tick+" / T"+frames[frames.length-1].tick;if(comparison){drawScenarios();showDivergence()}drawGraph(f);drawTrajectory(f);showPhenomena(f);caseOptions(f);showInformationProfiles(f);showSequence(f);showOrganizationSequence(f);showNormSequence(f);showCrossLayerSequence(f);showStructureSequence(f);showEnvironmentSequence(f);showInstitutions(f);showCollectives(f);showOrganizations(f);showGovernance(f);showDialogue(f);showEvents(f);$("source").textContent="Receipt prefix "+f.receipt_cutoff+" · journal "+f.journal_hash+" · report "+(comparison?data.scenarios[Number($("scenario-focus").value)].report_hash:data.report_hash)+(comparison?" · comparison "+data.comparison_hash:"")}
function pause(){if(timer!==null){clearInterval(timer);timer=null}$("play").textContent="Play"}
function jump(i){index=Math.max(0,Math.min(frames.length-1,i));render()}
function historyMode(){if(live)$("follow").checked=false}
$("prev").addEventListener("click",()=>{historyMode();pause();jump(index-1)});
$("next").addEventListener("click",()=>{historyMode();pause();jump(index+1)});
$("play").addEventListener("click",()=>{historyMode();if(timer!==null){pause();return}if(index===frames.length-1)jump(0);$("play").textContent="Pause";timer=setInterval(()=>{if(index===frames.length-1){pause();return}jump(index+1)},850)});
tick.addEventListener("input",()=>{historyMode();pause();jump(Number(tick.value))});
actor.addEventListener("change",render);layer.addEventListener("change",render);filter.addEventListener("change",render);$("case-select").addEventListener("change",selectCase);$("sequence-start").addEventListener("change",()=>showSequence(frames[index]));$("organization-sequence-start").addEventListener("change",()=>showOrganizationSequence(frames[index]));$("organization-sequence-pair").addEventListener("change",()=>showOrganizationSequence(frames[index]));$("norm-sequence-start").addEventListener("change",()=>showNormSequence(frames[index]));$("norm-sequence-root").addEventListener("change",()=>showNormSequence(frames[index]));$("cross-sequence-start").addEventListener("change",()=>showCrossLayerSequence(frames[index]));$("cross-sequence-seed").addEventListener("change",()=>showCrossLayerSequence(frames[index]));$("structure-sequence-start").addEventListener("change",()=>showStructureSequence(frames[index]));$("structure-sequence-seed").addEventListener("change",()=>showStructureSequence(frames[index]));$("environment-sequence-start").addEventListener("change",()=>showEnvironmentSequence(frames[index]));$("environment-sequence-organizer").addEventListener("change",()=>showEnvironmentSequence(frames[index]));render();
if(live){
 $("live-controls").hidden=false;
 $("follow").addEventListener("change",()=>{if($("follow").checked){pause();jump(frames.length-1)}});
 async function poll(){
  try{
   const after=frames.length, anchor=frames[after-1].journal_hash;
   const response=await fetch("/updates?"+new URLSearchParams({after:String(after),anchor}),{cache:"no-store"});
   if(!response.ok)throw Error("Source rejected update (HTTP "+response.status+")");
   const update=await response.json();
   if(update.schema!=="sociolab.agent-society-update.v11"||update.after!==after||update.anchor!==anchor||
      !Array.isArray(update.frames)||update.frames.some((f,i)=>f.tick!==after+i)||
      update.journal_hash!==(update.frames.length?update.frames[update.frames.length-1].journal_hash:anchor))
       throw Error("Observation prefix mismatch");
   if(update.frames.length){
    frames.push(...update.frames);
    data.journal_hash=update.journal_hash;data.report_hash=update.report_hash;tick.max=frames.length-1;
    if($("follow").checked){pause();jump(frames.length-1)}else render();
   }
   $("live-status").textContent="Live · T"+frames[frames.length-1].tick;
   setTimeout(poll,1000);
  }catch(error){
   $("live-status").textContent="Updates stopped: "+error.message+". Reload after source repair.";
  }
 }
 $("live-status").textContent="Connecting…";poll();
}
</script>
</body></html>
"""

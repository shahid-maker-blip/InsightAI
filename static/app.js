let selectedDocumentId = null;
let currentSummaryId = null;
let currentSummaryText = "";
let currentSummaryTitle = "InsightAI Summary";
let currentReaderText = "";
const $ = id => document.getElementById(id);
async function api(url, options={}) {
  const response = await fetch(url, options);
  const type = response.headers.get("content-type") || "";
  const data = type.includes("application/json") ? await response.json() : await response.text();
  if (!response.ok) throw new Error(data.detail || data || "Request failed");
  return data;
}
function status(message, type="") { $("uploadStatus").textContent=message; $("uploadStatus").className="notice "+type; }
function escapeHtml(value){return String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
async function checkHealth(){
  try { await api("/api/health"); $("connection").textContent="AI service connected"; document.querySelector(".status-dot").classList.add("ok"); }
  catch { $("connection").textContent="Backend unavailable"; }
}
async function loadDocuments(){
  try {
    const docs=await api("/api/documents"); $("docCount").textContent=docs.length;
    const term=$("docSearch").value.toLowerCase();
    const filtered=docs.filter(d=>d.filename.toLowerCase().includes(term));
    if(!filtered.length){$("documents").innerHTML='<div class="empty">No matching documents.</div>';return;}
    $("documents").innerHTML=filtered.map(d=>`<div class="doc-item">
      <div class="doc-info"><strong title="${escapeHtml(d.filename)}">${escapeHtml(d.filename)}</strong><small>${d.characters.toLocaleString()} characters · ${new Date(d.created_at).toLocaleDateString()}</small></div>
      <div class="doc-actions"><button class="mini" onclick="selectDoc(${d.id},'${encodeURIComponent(d.filename)}')">Select</button><button class="mini" onclick="viewDoc(${d.id})">View</button><button class="mini danger" onclick="removeDoc(${d.id})">Delete</button></div>
    </div>`).join("");
  } catch(e){$("documents").innerHTML='<div class="empty">Could not load documents. Is the backend running?</div>';}
}
async function loadSummaries(){
  try{
    const items=await api("/api/summaries");
    $("summaryCount").textContent=items.length;$("summaryStat").textContent=items.length;
    $("savedSummaries").innerHTML=items.length?items.map(s=>`<div class="saved-item">
      <button class="saved-open" onclick="openSummary(${s.id})"><strong>${escapeHtml(s.title)}</strong><small>${new Date(s.created_at).toLocaleDateString()}</small></button>
      <button class="saved-delete" title="Delete summary" onclick="deleteSummary(${s.id})">×</button>
    </div>`).join(""):'<div class="side-empty">Your saved summaries will appear here.</div>';
  }catch(e){$("savedSummaries").innerHTML='<div class="side-empty">Could not load saved summaries.</div>';}
}
function selectDoc(id, encodedName){
  selectedDocumentId=id; $("selectedDoc").textContent="Selected: "+decodeURIComponent(encodedName);
  $("answer").textContent="Ask a question about this document."; $("summary").textContent="";
  $("currentExport").hidden=true; currentSummaryId=null;
}
async function viewDoc(id){
  try{
    const doc=await api(`/api/documents/${id}`);
    currentReaderText=doc.text;$("readerTitle").textContent=doc.filename;$("readerText").textContent=doc.text;
    $("reader").classList.add("visible");$("reader").scrollIntoView({behavior:"smooth",block:"nearest"});
  }catch(e){alert(e.message);}
}
async function removeDoc(id){
  if(!confirm("Delete this document? Saved summaries will remain available."))return;
  try{await api(`/api/documents/${id}`,{method:"DELETE"});if(selectedDocumentId===id){selectedDocumentId=null;$("selectedDoc").textContent="No document selected.";}await loadDocuments();await loadSummaries();}
  catch(e){alert(e.message);}
}
async function openSummary(id){
  try{
    const s=await api(`/api/summaries/${id}`);
    currentSummaryId=s.id;currentSummaryText=s.content;currentSummaryTitle=s.title;
    $("summary").textContent=s.content;$("answer").textContent="Saved summary opened from your library.";
    $("currentExport").hidden=false;
    $("summary").scrollIntoView({behavior:"smooth",block:"nearest"});
  }catch(e){alert(e.message);}
}
async function deleteSummary(id){
  if(!confirm("Delete this saved summary?"))return;
  try{await api(`/api/summaries/${id}`,{method:"DELETE"});if(currentSummaryId===id){currentSummaryId=null;currentSummaryText="";$("currentExport").hidden=true;$("summary").textContent="";}await loadSummaries();}
  catch(e){alert(e.message);}
}
async function saveSummary(title, content){
  const saved=await api("/api/summaries",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title,content,document_id:selectedDocumentId})});
  currentSummaryId=saved.id;currentSummaryText=saved.content;currentSummaryTitle=saved.title;$("currentExport").hidden=false;await loadSummaries();return saved;
}
async function exportSummary(format){
  if(!currentSummaryId){alert("Save or generate a summary first.");return;}
  try{
    const response=await fetch(`/api/summaries/${currentSummaryId}/export?format=${format}`);
    if(!response.ok){const err=await response.json().catch(()=>({detail:"Export failed"}));throw new Error(err.detail);}
    const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement("a");
    a.href=url;a.download=`${currentSummaryTitle.replace(/[^a-z0-9-_ ]/gi,"_")}.${format}`;document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);
  }catch(e){alert(e.message);}
}
$("fileInput").addEventListener("change",async e=>{
  const file=e.target.files[0];if(!file)return;
  if(file.size>15*1024*1024){status("File is larger than 15 MB. Please choose a smaller file.","error");return;}
  const form=new FormData();form.append("file",file);status("Uploading and extracting text...");
  try{const result=await api("/api/documents",{method:"POST",body:form});status(`Uploaded ${result.filename} successfully.`,"success");await loadDocuments();selectDoc(result.id,encodeURIComponent(result.filename));}
  catch(err){status(err.message,"error");}e.target.value="";
});
$("askBtn").addEventListener("click",async()=>{
  const question=$("question").value.trim();if(!question){$("answer").textContent="Please enter a question first.";return;}
  $("askBtn").disabled=true;$("answer").textContent="Thinking...";
  try{const result=await api("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({question,document_id:selectedDocumentId})});$("answer").textContent=result.answer;}
  catch(e){$("answer").textContent=e.message;}finally{$("askBtn").disabled=false;}
});
$("summaryBtn").addEventListener("click",async()=>{
  if(!selectedDocumentId){$("summary").textContent="Select a document first.";return;}
  $("summaryBtn").disabled=true;$("summary").textContent="Generating summary...";
  try{
    const result=await api("/api/summarize",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({document_id:selectedDocumentId})});
    currentSummaryId=result.summary_id;currentSummaryText=result.summary;currentSummaryTitle="Document Summary";
    $("summary").textContent=result.summary;$("currentExport").hidden=false;await loadSummaries();
  }catch(e){$("summary").textContent=e.message;}finally{$("summaryBtn").disabled=false;}
});
$("saveAnswerBtn").addEventListener("click",async()=>{
  const content=$("answer").textContent.trim();
  if(!content||content==="Your answer will appear here."||content==="Thinking..."){alert("Generate an AI response first.");return;}
  const title=prompt("Name this saved summary:", "AI Notes - "+new Date().toLocaleDateString());
  if(title===null)return;
  try{await saveSummary(title,content);$("summary").textContent=content;alert("Saved to the left panel.");}
  catch(e){alert(e.message);}
});
$("currentExport").addEventListener("click",e=>{const format=e.target.dataset.format;if(format)exportSummary(format);});
$("refreshBtn").addEventListener("click",()=>{loadDocuments();loadSummaries();});
$("docSearch").addEventListener("input",loadDocuments);
$("closeReader").addEventListener("click",()=>$("reader").classList.remove("visible"));
$("downloadText").addEventListener("click",()=>{
  if(!currentReaderText)return;const blob=new Blob([currentReaderText],{type:"text/plain;charset=utf-8"});
  const url=URL.createObjectURL(blob);const a=document.createElement("a");a.href=url;a.download="extracted-document.txt";a.click();URL.revokeObjectURL(url);
});
$("navDocs").addEventListener("click",()=>$("libraryPanel").scrollIntoView({behavior:"smooth"}));
$("navHome").addEventListener("click",()=>window.scrollTo({top:0,behavior:"smooth"}));
checkHealth();loadDocuments();loadSummaries();

"use client";
import * as React from "react";
import {useConversationTransport} from "@/lib/conversations-state";
import {type ConversationSummary,type StaffMember,conversationDisplayName} from "@/lib/inbox-views";
import {Dialog,DialogContent,DialogHeader,DialogTitle,DialogDescription,DialogFooter} from "@/components/ui/dialog";
import {Button} from "@/components/ui/button";
import {Select,SelectTrigger,SelectValue,SelectContent,SelectItem} from "@/components/ui/select";
import {toast} from "@/components/ui/sonner";

const UNASSIGNED = "__unassigned__";
const CHOOSE = "__choose__";

function AssigneePicker({title,description,onClose,onConfirm,initial}:{title:string;description:string;onClose:()=>void;onConfirm:(id:string|null)=>Promise<void>;initial?:string|null}) {
  const {request,lifetime}=useConversationTransport();
  const [staff,setStaff]=React.useState<StaffMember[]>([]);
  const [status,setStatus]=React.useState("loading");
  const [retry,setRetry]=React.useState(0);
  const [value,setValue]=React.useState(initial === undefined ? CHOOSE : initial ?? UNASSIGNED);
  const [busy,setBusy]=React.useState(false);
  React.useEffect(()=>{let live=true;setStatus("loading");void request<StaffMember[]>("/api/v1/staff").then(s=>{if(live){setStaff(s);setStatus("ready");}}).catch(()=>{if(live)setStatus("error");});return()=>{live=false;};},[request,retry]);
  async function confirm(){if(status!=="ready"||value===CHOOSE||!lifetime.lock("save"))return;setBusy(true);try{await onConfirm(value===UNASSIGNED?null:value);if(lifetime.current())onClose();}catch{if(lifetime.current())toast.error("Could not update assignment");}finally{lifetime.unlock("save");if(lifetime.current())setBusy(false);}}
  return <Dialog open onOpenChange={v=>{if(!v&&!busy)onClose();}}><DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto"><DialogHeader><DialogTitle>{title}</DialogTitle><DialogDescription>{description}</DialogDescription></DialogHeader>{status!=="ready"?<p role="status" className="text-sm text-muted-foreground">{status==="loading"?"Loading staff…":"Staff unavailable."} {status==="error"&&<button type="button" onClick={()=>setRetry(n=>n+1)} className="underline hover:text-foreground">Retry staff</button>}</p>:<div className="space-y-1.5"><p id="assignee-label" className="text-xs font-medium text-foreground">Conversation assignee</p><Select value={value} onValueChange={setValue} disabled={busy}><SelectTrigger aria-labelledby="assignee-label" className="h-11 min-h-11 text-sm"><SelectValue placeholder="Choose an assignee or Unassigned" /></SelectTrigger><SelectContent>{initial === undefined && <SelectItem value={CHOOSE}>Choose an assignee or Unassigned</SelectItem>}<SelectItem value={UNASSIGNED}>Unassigned</SelectItem>{staff.map(s=><SelectItem key={s.user_id} value={s.user_id}>{s.email??s.user_id}</SelectItem>)}</SelectContent></Select></div>}<DialogFooter><Button variant="outline" onClick={onClose} disabled={busy}>Cancel</Button><Button onClick={()=>void confirm()} disabled={busy||status!=="ready"||value===CHOOSE}>{busy?"Saving…":"Assign"}</Button></DialogFooter></DialogContent></Dialog>;
}
export function AssignDialog({conv,onClose,onAssigned}:{conv:ConversationSummary|null;onClose:()=>void;onAssigned:(c:ConversationSummary)=>void}) {
 const {request}=useConversationTransport(conv?.id);
 if(!conv)return null;
 return <AssigneePicker key={conv.id} initial={conv.assigned_to ?? null} title="Assign conversation" description={`Assign ${conversationDisplayName(conv)}. Contact owner is separate.`} onClose={onClose} onConfirm={async id=>{const c=await request<ConversationSummary>(`/api/v1/conversations/${conv.id}/assign`,{method:"POST",body:JSON.stringify({assigned_to:id})});onAssigned(c);}}/>;
}
export function BulkAssignDialog({open,count,onClose,onConfirm}:{open:boolean;count:number;onClose:()=>void;onConfirm:(id:string|null)=>Promise<void>}) {return open?<AssigneePicker title={`Assign ${count} conversations`} description="Only selected visible conversations change. Contact owners are unchanged." onClose={onClose} onConfirm={onConfirm}/>:null;}

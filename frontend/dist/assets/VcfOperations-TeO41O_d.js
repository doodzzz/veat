import{j as s,N as G,u as X,a as Y,b as Z,l as h,P as D,Z as J,c as $,L as ee,e as r,i as c,o as se,I as A,T as j,y as x,v as te,C as m,D as l,B as ne,x as C,G as ae}from"./index-53BuXiKv.js";import{F as ie}from"./VcfTopology-Dgiq-JqD.js";import{c as i,F as re}from"./rowkit-DnKd_moa.js";const oe={Expired:"critical",Expiring:"medium",OK:"ready"},ce={GREEN:"ready",YELLOW:"medium",ORANGE:"high",RED:"critical",HEALTHY:"ready",OK:"ready",ONLINE:"ready"},N=d=>String(d??"").match(/^\d+(\.\d+){0,3}/)?.[0]??String(d??""),T=({v:d})=>d?s.jsx(r,{status:oe[String(d)]??"na",text:String(d)}):s.jsx("span",{className:"muted",children:"–"}),f=({v:d})=>d?s.jsx(r,{status:ce[String(d).toUpperCase()]??"medium",text:String(d)}):s.jsx("span",{className:"muted",children:"–"});function le({rows:d,csv:w}){const t=[{key:"severity",label:"Severity",value:a=>["critical","high","medium","low","info"].indexOf(a.severity),csv:a=>a.severity,render:a=>s.jsx(r,{status:a.severity})},{key:"title",label:"Check",render:a=>s.jsx("b",{children:a.title})},{key:"instance",label:"Instance",render:a=>a.instance??s.jsx("span",{className:"muted",children:"fleet"})},{key:"object",label:"Object"},{key:"detail",label:"Detail",className:""},{key:"recommendation",label:"What to do",className:"",hidden:!0},{key:"reference",label:"Reference",render:a=>a.reference?s.jsxs("a",{href:a.reference,target:"_blank",rel:"noopener",children:["Source ",s.jsx(A,{name:"external",size:12})]}):"–",csv:a=>a.reference},{key:"rule_id",label:"Rule",hidden:!0}];return s.jsx(l,{rows:d,cols:t,rowKey:(a,u)=>`${a.rule_id}|${a.object}|${u}`,csv:w,search:!0,empty:"No finding.",initialSort:{key:"severity",dir:"asc"}})}function de(){const d=X(),{data:w}=Y(),{data:t,error:a}=Z("vcf-operations"),[u,L]=h.useState("overview"),[g,I]=h.useState("components"),[k,K]=h.useState("bad"),[y,R]=h.useState("bad"),[F,P]=h.useState("veat"),[_,V]=h.useState(null);if(a)return s.jsxs("div",{className:"page",style:{maxWidth:900},children:[s.jsx(D,{title:"VCF Operations"}),s.jsxs(J,{title:"No VCF Operations export in this project",children:["Collect VCF Operations 9.1 or later with VEAT Collector 1.10 or later (",s.jsx("span",{className:"mono",children:"collect --source vcfops"}),", or Source › VCF Operations on its web page) and import the ",s.jsx("span",{className:"mono",children:"VEAT-Collector_vcfops_export_…xlsx"})," workbook under"," ",s.jsx($,{to:`/p/${d}/sources`,children:"Data sources"}),", together with the exports of the domains' vCenters."]})]});if(!t)return s.jsx(ee,{what:"VCF Operations"});const o=t.summary,p=t.fleets[0]??{},v=w?.settings.vcf_release??"",S=t.certificates.filter(e=>e.expiry_state==="Expired"||e.expiry_state==="Expiring"||e.auto_renew_failure),E=t.passwords.filter(e=>e.expiry_state==="Expired"||e.expiry_state==="Expiring"||String(e.status).toUpperCase()==="EXPIRED"),O=t.components.filter(e=>e.behind),b=(e,n,W)=>V({title:e,row:n,sub:W}),H=[...i(`instance:Instance:b
release:VCF release
-is_primary:Primary:bool
mgmt_vcenter:Management vCenter
sddc_lcm:SDDC Lifecycle
-sddc_group:SDDC group
-runtime:VCF Services Runtime
-depot:Software depot
domains:Domains:int`,{instance:{render:e=>s.jsxs("button",{className:"link",onClick:()=>b(e.instance,e,"VCF instance"),children:[s.jsx("b",{children:e.instance}),e.is_primary?s.jsx("span",{className:"muted",children:" · primary"}):null]})},domains:{render:e=>s.jsxs(s.Fragment,{children:[c(e.domains)," ",s.jsxs("span",{className:"muted",children:["· ",c(e.domains_configured)," configured · ",c(e.domains_linked)," with a vCenter export"]})]})}}),{key:"status",label:"Status",value:e=>e.status,render:e=>s.jsx(f,{v:e.status})},{key:"components_behind",label:`Behind VCF ${v}`,num:!0,render:e=>e.components_behind?s.jsx(r,{status:"medium",text:`${e.components_behind} of ${e.components}`}):s.jsx("span",{className:"muted",children:"–"})},{key:"full_backup",label:"Full backup",render:e=>e.full_backup==="Off"?s.jsx(r,{status:"high",text:"Off"}):e.full_backup??"–"},...i(`-incremental_backup:Incremental backup
-backup_retention:Backup retention
-backup_storage:Backup storage
integration:VCF integration
last_collected:Last collected:date
-hours_since_collect:Hours since collection:int
-group_cert_expires:SDDC group certificate expires:date
-depot_cert_expires:Software depot certificate expires:date
-clusters:Clusters:int
-hosts_vc:Hosts (vCenter exports):int
-esx_ops:ESX hosts (VCF Operations):int`)],B=[{key:"label",label:"Domain",render:e=>s.jsx("button",{className:"link",onClick:()=>b(e.label,e,`${e.type} domain · ${e.instance}`),children:s.jsx("b",{children:e.label})})},...i(`instance:Instance
type:Type
vcenter:vCenter`),{key:"state",label:"State in VCF Operations",render:e=>e.state==="Configured"?e.state:s.jsx(r,{status:"medium",text:e.state})},{key:"health",label:"Health",render:e=>s.jsx(f,{v:e.health})},{key:"vc_export",label:"vCenter export",value:e=>e.vc_export??"",render:e=>e.vc_source!=null?s.jsxs(s.Fragment,{children:[e.vc_export," ",s.jsxs("span",{className:"muted",children:["· ",c(e.clusters)," clusters · ",c(e.hosts_vc)," hosts · ",c(e.vms)," VMs"]})]}):e.state==="Configured"?s.jsx(r,{status:"low",text:"not imported"}):s.jsx("span",{className:"muted",children:"–"})},{key:"certs_bad",label:"Certificates",value:e=>e.certs_bad,render:e=>s.jsxs(s.Fragment,{children:[c(e.certificates),e.certs_bad?s.jsxs(s.Fragment,{children:[" · ",s.jsx(r,{status:"medium",text:`${e.certs_bad} expiring`})]}):null]})},{key:"pw_bad",label:"Passwords",value:e=>e.pw_bad,render:e=>s.jsxs(s.Fragment,{children:[c(e.passwords),e.pw_bad?s.jsxs(s.Fragment,{children:[" · ",s.jsx(r,{status:"medium",text:`${e.pw_bad} expiring`})]}):null]})},...i(`-esx_ops:ESX hosts (VCF Operations):int
-vc_export_version:vCenter version
-domain_id:Domain ID`)],M=[{key:"component",label:"Component",render:e=>s.jsx("button",{className:"link",onClick:()=>b(e.component,e,`${e.scope} component${e.instance?` · ${e.instance}`:""}`),children:s.jsx("b",{children:e.component})})},{key:"owner",label:"Fleet / instance"},{key:"version",label:"Version",className:"nowrap",render:e=>s.jsx("span",{title:e.version,children:N(e.version)})},{key:"bom_version",label:`VCF ${v}`,className:"nowrap",value:e=>e.bom_version??e.target_release,render:e=>e.behind?s.jsx(r,{status:"medium",text:`behind · ${N(e.bom_version??e.target_release)}`}):e.ahead?s.jsx(r,{status:"low",text:"newer"}):s.jsx(r,{status:"ready",text:"current"})},...i(`deployment:Deployment
-type:Type
-size:Size
fqdn:FQDN`,{deployment:{className:"nowrap"}}),{key:"status",label:"Status",render:e=>e.status&&e.status!=="Running"?s.jsx(r,{status:"high",text:e.status}):e.status??"–"},...i(`-nodes:Nodes:int
-vcenter:vCenter
-runtime:VCF Services Runtime
-import_status:Import status
cert_days:Certificate days left:int
-cert_expires:Certificate expires:date`)],q=[{key:"expiry_state",label:"State",value:e=>["Expired","Expiring","OK"].indexOf(e.expiry_state),csv:e=>e.expiry_state,render:e=>s.jsx(T,{v:e.expiry_state})},...i(`days:Days to expire:int
appliance:Appliance
appliance_fqdn:Appliance FQDN:b
instance:Instance
domain:Domain
-vcf_component:VCF component
-category:Category
-issued_to_cn:Issued to (CN)
issued_by:Issued by
-ca_type:CA type
expires:Expires:date
auto_renew:Auto renew
auto_renew_failure:Auto renew failure
-san_dns:SAN DNS
-status:Status
-management_level:Management level`,{instance:{className:"nowrap"},domain:{className:"nowrap"},expires:{className:"nowrap"}})],U=[{key:"expiry_state",label:"State",value:e=>["Expired","Expiring","OK",""].indexOf(e.expiry_state??""),csv:e=>e.expiry_state,render:e=>s.jsx(T,{v:e.expiry_state})},...i(`days:Days to expire:int
appliance:Appliance
appliance_fqdn:Appliance FQDN:b
user:User
instance:Instance
domain:Domain
-account_type:Account type
-credential_type:Credential type
status:Status
last_changed:Last changed:date
age_days:Age (days):int
expires:Expires:date
-managed_by:Managed by
-alias:Alias`,{instance:{className:"nowrap"},domain:{className:"nowrap"},expires:{className:"nowrap"},last_changed:{className:"nowrap"}})],z=[{key:"overview",label:"Fleet"},{key:"instances",label:"Instances & domains",count:t.instances.length},{key:"components",label:"Components & versions",count:t.components.length},{key:"certificates",label:"Certificates",count:t.certificates.length},{key:"passwords",label:"Passwords",count:t.passwords.length},{key:"inventory",label:"VCF integration",count:t.inventory.length},{key:"findings",label:"Findings",count:t.checks.length}],Q=[["VCF Operations",s.jsxs(s.Fragment,{children:[s.jsx("b",{children:p.ops_server})," · ",p.version??"?"," · node ",s.jsx(f,{v:p.node_status})]})],["Fleet Lifecycle",s.jsxs(s.Fragment,{children:[p.fleet_version??"–",p.fleet_address?s.jsxs("span",{className:"muted",children:[" · ",p.fleet_address]}):null,p.fleet_up===!1?s.jsxs(s.Fragment,{children:[" · ",s.jsx(r,{status:"critical",text:"down"})]}):null]})],["Upgrades offered",p.available_targets||s.jsx("span",{className:"muted",children:"none"})],["Target release (project)",s.jsxs(s.Fragment,{children:["VCF ",v," ",s.jsx($,{to:`/p/${d}/settings`,className:"muted",children:"change"})]})],["Exported",s.jsxs(s.Fragment,{children:[se(p.exported_at)," ",s.jsxs("span",{className:"muted",children:["· VEAT-Collector ",p.collector_version??"?",p.anonymized?" · anonymized":""]})]})],["Warning windows",`certificates ${p.cert_warn_days??30} days · passwords ${p.password_warn_days??14} days`],["Account roles",p.roles||"–"]];return s.jsxs("div",{className:"page",children:[s.jsx(D,{title:"VCF Operations",sub:"The VCF fleet as VCF Operations sees it: instances and domains, deployed components and their versions, management services, certificates and passwords.",children:s.jsxs($,{className:"btn",to:`/p/${d}/topology?view=vcf`,children:[s.jsx(A,{name:"topology"})," Fleet topology"]})}),s.jsxs("div",{className:"stack",children:[s.jsxs("div",{className:"grid g4",children:[s.jsx(j,{label:"VCF instances",value:c(o.instances),foot:`${x(o.domains_configured,"domain")} configured of ${c(o.domains)} · ${c(o.mgmt_domains)} management`}),s.jsx(j,{label:"vCenter exports",value:`${c(o.domains_linked)} / ${c(o.domains_configured)}`,unit:"domains",foot:o.domains_linked?`${x(o.clusters,"cluster")} · ${x(o.hosts_vc,"host")}`:"No domain vCenter imported yet"}),s.jsx(j,{label:`Behind VCF ${v}`,value:c(o.components_behind),unit:`of ${c(o.components)} components`,foot:o.components_not_running?`${x(o.components_not_running,"component")} not running`:"All components running"}),s.jsx(j,{label:"Certificates & passwords",value:c(o.certs_expired+o.pw_expired),unit:"expired",foot:`${x(o.certs_expiring,"certificate")} and ${x(o.pw_expiring,"password")} expiring`})]}),s.jsx(te,{tabs:z,value:u,onChange:L}),u==="overview"&&s.jsxs("div",{className:"grid g2",children:[s.jsx(m,{title:"Fleet",children:s.jsx("dl",{className:"facts",children:Q.map(([e,n])=>s.jsxs(h.Fragment,{children:[s.jsx("dt",{children:e}),s.jsx("dd",{children:n})]},e))})}),s.jsx(m,{title:"Needs attention",hint:"The most severe findings; all of them under Findings",children:t.checks.some(e=>["critical","high"].includes(e.severity))?s.jsx("div",{className:"attn-list",children:t.checks.filter(e=>["critical","high"].includes(e.severity)).slice(0,10).map((e,n)=>s.jsxs("div",{children:[s.jsx(r,{status:e.severity}),s.jsx("span",{children:e.detail})]},n))}):s.jsx("span",{className:"muted",children:"Nothing critical or high."})}),s.jsx(m,{title:"VCF Operations services",flush:!0,children:s.jsx(l,{rows:t.node_services,cols:[{key:"service",label:"Service",render:e=>s.jsx("b",{children:e.service})},{key:"health",label:"Health",render:e=>s.jsx(f,{v:e.health})},{key:"details",label:"Details"},{key:"uptime_hours",label:"Uptime (h)",num:!0,render:e=>c(e.uptime_hours)}],rowKey:e=>e.service,csv:"vcf-operations-services"})}),s.jsx(m,{title:"Management services",hint:"Fleet-level and instance-level services and the endpoint VCF Operations knows for each",flush:!0,children:s.jsx(l,{rows:t.services,cols:i(`service:Service:b
instance:Instance
version:Version
status:Status
cert_days:Certificate days left:int`,{instance:{className:"nowrap",render:e=>e.instance||s.jsx("span",{className:"muted",children:"fleet"})},version:{className:"nowrap",render:e=>s.jsx("span",{title:e.version,children:N(e.version)})}}),rowKey:(e,n)=>`${e.service}|${n}`,csv:"vcf-management-services-summary"})})]}),u==="instances"&&s.jsxs(s.Fragment,{children:[s.jsx(m,{title:"VCF instances",flush:!0,children:s.jsx(l,{rows:t.instances,cols:H,rowKey:e=>`${e.source_id}|${e.instance}`,csv:"vcf-instances"})}),s.jsx(m,{title:"Domains",hint:"Each domain's vCenter is matched to a vCenter export in this project by name",flush:!0,children:s.jsx(l,{rows:t.domains,cols:B,rowKey:e=>`${e.source_id}|${e.domain_id}`,csv:"vcf-domains",search:!0})})]}),u==="components"&&s.jsxs(m,{title:"Deployed components",hint:`Versions against the bill of materials of VCF ${v} (Fleet Lifecycle's release list)`,actions:s.jsx(C,{value:g,onChange:I,options:[{key:"components",label:`Components (${t.components.length})`},{key:"nodes",label:`Nodes (${t.nodes.length})`},{key:"services",label:`Services (${t.services.length})`},{key:"releases",label:"Releases"}]}),flush:!0,children:[g==="components"&&s.jsxs(s.Fragment,{children:[O.length>0&&s.jsx("div",{style:{padding:"10px 14px 0"},children:s.jsxs(ne,{kind:"warn",children:[x(O.length,"component")," run an older version than VCF ",v,". Upgrade the fleet first (VCF Operations, Fleet Lifecycle and the fleet components), then each instance."]})}),s.jsx(l,{rows:t.components,cols:M,rowKey:e=>`${e.source_id}|${e.component_id}`,csv:"vcf-components",search:!0})]}),g==="nodes"&&s.jsx(l,{rows:t.nodes,cols:i(`component:Component:b
node:Node
instance:Instance
node_type:Node type
fqdn:FQDN
ip:IP address
version:Version
status:Status`,{status:{render:e=>e.status&&!["running","healthy","ok","ready","active"].includes(String(e.status).toLowerCase())?s.jsx(r,{status:"medium",text:e.status}):e.status}}),rowKey:(e,n)=>`${e.component}|${e.node}|${n}`,csv:"vcf-component-nodes",search:!0}),g==="services"&&s.jsx(l,{rows:t.services,cols:i(`service:Service:b
scope:Scope
instance:Instance
version:Version
status:Status
fqdn:FQDN
runtime:VCF Services Runtime
registered:Registered in VCF Operations:bool
endpoint:Endpoint
cert_days:Certificate days left:int
-cert_subject:Certificate subject
-cert_expires:Certificate expires:date`),rowKey:(e,n)=>`${e.service}|${n}`,csv:"vcf-management-services",search:!0}),g==="releases"&&s.jsx(l,{rows:t.releases,cols:i(`release:VCF release:b
component:Component
type:Type
lifecycle_by:Lifecycle by
versions:Versions`),rowKey:(e,n)=>`${e.release}|${e.type}|${n}`,csv:"vcf-release-versions",search:!0})]}),u==="certificates"&&s.jsx(m,{title:"Certificates",hint:"Every fleet-managed certificate, soonest expiry first",actions:s.jsx(C,{value:k,onChange:K,options:[{key:"bad",label:`Expired, expiring or failing (${S.length})`},{key:"all",label:`All (${t.certificates.length})`},{key:"cas",label:`Certificate authorities (${t.authorities.length})`}]}),flush:!0,children:k==="cas"?s.jsx(l,{rows:t.authorities,cols:i(`type:Type:b
server_url:Server URL
template:Template
auth:Authentication
common_name:Common name
organization:Organization
-country:Country
client_cn:Client certificate CN
client_expires:Client certificate expires:date`),rowKey:(e,n)=>`${e.type}|${n}`,csv:"vcf-certificate-authorities"}):s.jsx(l,{rows:k==="bad"?S:t.certificates,cols:q,rowKey:(e,n)=>`${e.appliance_fqdn}|${e.issued_to_cn}|${n}`,csv:"vcf-certificates",search:!0,onRow:e=>b(String(e.appliance_fqdn),e,"Certificate")})}),u==="passwords"&&s.jsxs(m,{title:"Password accounts",hint:"Every fleet-managed account, soonest expiry first; the passwords themselves are never collected",actions:s.jsx(C,{value:y,onChange:R,options:[{key:"bad",label:`Expired or expiring (${E.length})`},{key:"all",label:`All (${t.passwords.length})`},{key:"policies",label:`Policies (${t.policies.length})`},{key:"compliance",label:`Compliance (${t.compliance.length+t.policy_components.length})`}]}),flush:!0,children:[(y==="bad"||y==="all")&&s.jsx(l,{rows:y==="bad"?E:t.passwords,cols:U,rowKey:(e,n)=>`${e.appliance_fqdn}|${e.user}|${n}`,csv:"vcf-passwords",search:!0}),y==="policies"&&s.jsx(l,{rows:t.policies,cols:i(`policy:Policy:b
fleet_wide:Fleet-wide:bool
min_length:Minimum length:int
history:History:int
expiration_days:Expiration (days):int
warning_days:Warning (days):int
lockout_failures:Lockout after failures:int
updated:Updated:date`),rowKey:e=>String(e.policy_id??e.policy),csv:"vcf-password-policies"}),y==="compliance"&&s.jsxs(s.Fragment,{children:[s.jsx(l,{rows:t.compliance,cols:i(`level:Level
component_group:Component group:b
policy:Policy
compliance:Compliance
checked:Checked:date`,{compliance:{render:e=>s.jsx(r,{status:e.compliance==="COMPLIANT"?"ready":"medium",text:String(e.compliance).replace(/_/g," ").toLowerCase()})}}),rowKey:(e,n)=>`${e.component_group}|${n}`,csv:"vcf-password-compliance"}),s.jsx(l,{rows:t.policy_components,cols:i(`component:Component
resource:Resource:b
fqdn:FQDN
compliance:Compliance
current:Current constraints
desired:Desired constraints`,{compliance:{render:e=>s.jsx(r,{status:e.compliance==="COMPLIANT"?"ready":"medium",text:String(e.compliance).replace(/_/g," ").toLowerCase()})}}),rowKey:(e,n)=>`${e.resource}|${n}`,csv:"vcf-password-policy-components"})]})]}),u==="inventory"&&s.jsx(m,{title:"VCF integration inventory",hint:"The resources of the VMware Cloud Foundation integration in VCF Operations; their properties are under Inventory › VCF Operations",flush:!0,children:s.jsx(l,{rows:t.inventory,cols:i(`resource_kind:Resource kind
name:Name:b
health:Health
health_score:Health score:num
state:State
collection_status:Collection status
integration:VCF integration
-identifiers:Identifiers
created:Created:date`,{health:{render:e=>s.jsx(f,{v:e.health})}}),rowKey:(e,n)=>`${e.resource_kind}|${e.name}|${n}`,csv:"vcf-integration-inventory",search:!0})}),u==="findings"&&s.jsx(m,{title:"Findings",hint:F==="veat"?"VEAT's VCF Operations checks; they are also under Health findings":"What VEAT Collector reported (vcfopsHealth)",actions:s.jsx(C,{value:F,onChange:P,options:[{key:"veat",label:`VEAT checks (${t.checks.length})`},{key:"collector",label:`Collector health (${t.health.length})`}]}),flush:!0,children:F==="veat"?s.jsx(le,{rows:t.checks,csv:"vcf-operations-findings"}):s.jsx(l,{rows:t.health,cols:i(`kind:Kind
name:Name:b
instance:Instance
message:Message`),rowKey:(e,n)=>`${n}`,csv:"vcf-operations-collector-health",search:!0})})]}),_&&s.jsx(ae,{title:_.title,sub:_.sub,onClose:()=>V(null),children:s.jsx(re,{row:_.row,skip:["ops_server","vc_source","matched_by","configured","esx_versions","mgmt_vc_source","label"],labels:ie})})]})}function he(){return s.jsx(G,{children:s.jsx(de,{})})}export{he as default};

import{j as s,N as se,u as te,a as ne,b as ae,l as g,P as L,$ as ie,c as $,L as re,e as a,z as h,i as l,q as oe,I as H,T as F,w as le,B as w,C as u,D as c,y as C,H as ce}from"./index-BNlu2vUy.js";import{F as de,a as pe}from"./VcfTopology-Dd8zFMjq.js";import{c as r,F as he}from"./rowkit-DcKJPiGc.js";const me={Expired:"critical",Expiring:"medium",OK:"ready"},ue={GREEN:"ready",YELLOW:"medium",ORANGE:"high",RED:"critical",HEALTHY:"ready",OK:"ready",ONLINE:"ready",GREY:"na"},y=d=>String(d??"").match(/^\d+(\.\d+){0,3}/)?.[0]??String(d??""),K=({v:d})=>d?s.jsx(a,{status:me[String(d)]??"na",text:String(d)}):s.jsx("span",{className:"muted",children:"–"}),x=({v:d})=>d?s.jsx(a,{status:ue[String(d).toUpperCase()]??"medium",text:String(d)}):s.jsx("span",{className:"muted",children:"–"});function xe({rows:d,csv:N}){const t=[{key:"severity",label:"Severity",value:o=>["critical","high","medium","low","info"].indexOf(o.severity),csv:o=>o.severity,render:o=>s.jsx(a,{status:o.severity})},{key:"title",label:"Check",render:o=>s.jsx("b",{children:o.title})},{key:"instance",label:"Instance",render:o=>o.instance??s.jsx("span",{className:"muted",children:"fleet"})},{key:"object",label:"Object"},{key:"detail",label:"Detail",className:""},{key:"recommendation",label:"What to do",className:"",hidden:!0},{key:"reference",label:"Reference",render:o=>o.reference?s.jsxs("a",{href:o.reference,target:"_blank",rel:"noopener",children:["Source ",s.jsx(H,{name:"external",size:12})]}):"–",csv:o=>o.reference},{key:"rule_id",label:"Rule",hidden:!0}];return s.jsx(c,{rows:d,cols:t,rowKey:(o,m)=>`${o.rule_id}|${o.object}|${m}`,csv:N,search:!0,empty:"No finding.",initialSort:{key:"severity",dir:"asc"}})}function ve(){const d=te(),{data:N}=ne(),{data:t,error:o}=ae("vcf-operations"),[m,R]=g.useState("overview"),[_,P]=g.useState("components"),[j,B]=g.useState("adapters"),[S,M]=g.useState("bad"),[f,q]=g.useState("bad"),[V,X]=g.useState("veat"),[k,E]=g.useState(null);if(o)return s.jsxs("div",{className:"page",style:{maxWidth:900},children:[s.jsx(L,{title:"VCF Operations"}),s.jsxs(ie,{title:"No VCF Operations export in this project",children:["Collect VCF Operations 9.1 or later with VEAT Collector 1.10 or later (",s.jsx("span",{className:"mono",children:"collect --source vcfops"}),", or Source › VCF Operations on its web page) and import the ",s.jsx("span",{className:"mono",children:"VEAT-Collector_vcfops_export_…xlsx"})," workbook under"," ",s.jsx($,{to:`/p/${d}/sources`,children:"Data sources"}),", together with the exports of the domains' vCenters."]})]});if(!t)return s.jsx(re,{what:"VCF Operations"});const i=t.summary,p=t.fleets[0]??{},v=N?.settings.vcf_release??"",D=t.certificates.filter(e=>e.expiry_state==="Expired"||e.expiry_state==="Expiring"||e.auto_renew_failure),A=t.passwords.filter(e=>e.expiry_state==="Expired"||e.expiry_state==="Expiring"||String(e.status).toUpperCase()==="EXPIRED"),O=t.components.filter(e=>e.behind),T=t.hosts.filter(e=>e.behind),U=!!i.no_release_list,I=t.adapters.filter(e=>e.problem||e.stale),b=(e,n,ee)=>E({title:e,row:n,sub:ee}),z=[...r(`instance:Instance:b
release:VCF release
-is_primary:Primary:bool
sddc_manager:SDDC Manager
-mgmt_vcenter:Management vCenter
-sddc_lcm:SDDC Lifecycle
-sddc_group:SDDC group
-runtime:VCF Services Runtime
-depot:Software depot
domains:Domains:int`,{instance:{render:e=>s.jsxs("button",{className:"link",onClick:()=>b(e.instance,e,"VCF instance"),children:[s.jsx("b",{children:e.instance}),e.is_primary?s.jsx("span",{className:"muted",children:" · primary"}):null]})},domains:{render:e=>s.jsxs(s.Fragment,{children:[l(e.domains)," ",s.jsxs("span",{className:"muted",children:["· ",l(e.domains_configured)," configured · ",l(e.domains_linked)," with a vCenter export"]})]})}}),{key:"health",label:"Health",value:e=>e.health,render:e=>s.jsx(x,{v:e.health})},{key:"status",label:"SDDC Lifecycle status",value:e=>e.status,render:e=>s.jsx(x,{v:e.status}),hidden:!t.instances.some(e=>e.status)},{key:"components_behind",label:`Behind VCF ${v}`,num:!0,render:e=>e.components_behind||e.hosts_behind?s.jsxs(s.Fragment,{children:[e.components_behind?s.jsx(a,{status:"medium",text:`${e.components_behind} of ${e.components}`}):null,e.hosts_behind?s.jsxs("span",{className:"muted",children:[" · ",h(e.hosts_behind,"ESX host")]}):null]}):s.jsx("span",{className:"muted",children:"–"})},{key:"adapter_problems",label:"Adapters",num:!0,render:e=>e.adapter_problems?s.jsx(a,{status:"medium",text:`${e.adapter_problems} reporting a problem`}):s.jsx("span",{className:"muted",children:"–"})},{key:"full_backup",label:"Full backup",render:e=>e.full_backup==="Off"?s.jsx(a,{status:"high",text:"Off"}):e.full_backup??"–",hidden:!t.instances.some(e=>e.full_backup)},...r(`-incremental_backup:Incremental backup
-backup_retention:Backup retention
-backup_storage:Backup storage
integration:VCF integration
last_collected:Last collected:date
-hours_since_collect:Hours since collection:int
-group_cert_expires:SDDC group certificate expires:date
-depot_cert_expires:Software depot certificate expires:date
-clusters:Clusters (vCenter exports):int
-hosts_vc:Hosts (vCenter exports):int
-clusters_ops:Clusters (VCF Operations):int
-esx_ops:ESX hosts (VCF Operations):int
-sddc_uuid:SDDC Manager UUID`)],W=[{key:"label",label:"Domain",render:e=>s.jsx("button",{className:"link",onClick:()=>b(e.label,e,`${e.type} domain · ${e.instance}`),children:s.jsx("b",{children:e.label})})},...r(`instance:Instance
type:Type
vcenter:vCenter
vcenter_version:vCenter version
-nsx:NSX Manager
-nsx_version:NSX version
-principal_storage:Principal storage`,{vcenter_version:{className:"nowrap",render:e=>e.vcenter_version?s.jsx("span",{title:e.vcenter_version,children:y(e.vcenter_version)}):"–"},nsx_version:{className:"nowrap",render:e=>e.nsx_version?s.jsx("span",{title:e.nsx_version,children:y(e.nsx_version)}):"–"}}),{key:"esx_ops",label:"ESX hosts",num:!0,render:e=>e.esx_ops?s.jsxs(s.Fragment,{children:[l(e.esx_ops)," ",s.jsxs("span",{className:"muted",children:["· ",h(e.clusters_ops,"cluster"),e.esx_versions_ops?` · ${String(e.esx_versions_ops).split(", ").map(y).join(", ")}`:""]}),e.hosts_behind?s.jsxs(s.Fragment,{children:[" ",s.jsx(a,{status:"medium",text:`${e.hosts_behind} behind`})]}):null]}):s.jsx("span",{className:"muted",children:"–"})},{key:"state",label:"State in VCF Operations",render:e=>e.state==="Configured"?e.state:s.jsx(a,{status:"medium",text:e.state})},{key:"health",label:"Health",render:e=>s.jsx(x,{v:e.health})},{key:"vc_export",label:"vCenter export",value:e=>e.vc_export??"",render:e=>e.vc_source!=null?s.jsxs(s.Fragment,{children:[e.vc_export," ",s.jsxs("span",{className:"muted",children:["· ",l(e.clusters)," clusters · ",l(e.hosts_vc)," hosts · ",l(e.vms)," VMs"]})]}):e.state==="Configured"?s.jsx(a,{status:"low",text:"not imported"}):s.jsx("span",{className:"muted",children:"–"})},{key:"certs_bad",label:"Certificates",value:e=>e.certs_bad,render:e=>s.jsxs(s.Fragment,{children:[l(e.certificates),e.certs_bad?s.jsxs(s.Fragment,{children:[" · ",s.jsx(a,{status:"medium",text:`${e.certs_bad} expiring`})]}):null]})},{key:"pw_bad",label:"Passwords",value:e=>e.pw_bad,render:e=>s.jsxs(s.Fragment,{children:[l(e.passwords),e.pw_bad?s.jsxs(s.Fragment,{children:[" · ",s.jsx(a,{status:"medium",text:`${e.pw_bad} expiring`})]}):null]})},...r(`-vcf_state:State in VCF
-vc_export_version:vCenter export version
-domain_id:Domain ID`)],Q=[{key:"component",label:"Component",render:e=>s.jsx("button",{className:"link",onClick:()=>b(e.component,e,`${e.scope} component${e.instance?` · ${e.instance}`:""}`),children:s.jsx("b",{children:e.component})})},{key:"owner",label:"Fleet / instance",render:e=>s.jsxs(s.Fragment,{children:[e.owner,e.domain?s.jsxs("span",{className:"muted",children:[" · ",e.domain]}):null]})},{key:"version",label:"Version",className:"nowrap",render:e=>s.jsx("span",{title:e.version,children:y(e.version)})},{key:"bom_version",label:`VCF ${v}`,className:"nowrap",value:e=>e.bom_version??e.target_release,render:e=>e.behind?s.jsx(a,{status:"medium",text:`behind · ${y(e.bom_version??e.target_release)}`}):e.ahead?s.jsx(a,{status:"low",text:"newer"}):e.behind===!1?s.jsx(a,{status:"ready",text:"current"}):s.jsx("span",{className:"muted",title:"No VCF version of its own to compare",children:"not compared"})},...r(`deployment:Deployment
-type:Type
-size:Size
fqdn:FQDN`,{deployment:{className:"nowrap"}}),{key:"health",label:"Health",render:e=>s.jsx(x,{v:e.health})},{key:"status",label:"Status",render:e=>e.from_fleet_lcm&&e.status&&e.status!=="Running"?s.jsx(a,{status:"high",text:e.status}):e.status??"–"},...r(`-source:Source
-nodes:Nodes:int
-vcenter:vCenter
-runtime:VCF Services Runtime
-import_status:Import status
cert_days:Certificate days left:int
-cert_expires:Certificate expires:date`)],G=[{key:"expiry_state",label:"State",value:e=>["Expired","Expiring","OK"].indexOf(e.expiry_state),csv:e=>e.expiry_state,render:e=>s.jsx(K,{v:e.expiry_state})},...r(`days:Days to expire:int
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
-management_level:Management level`,{instance:{className:"nowrap"},domain:{className:"nowrap"},expires:{className:"nowrap"}})],Y=[{key:"expiry_state",label:"State",value:e=>["Expired","Expiring","OK","No expiry date",""].indexOf(e.expiry_state??""),csv:e=>e.expiry_state,render:e=>s.jsx(K,{v:e.expiry_state})},...r(`days:Days to expire:int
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
-alias:Alias`,{instance:{className:"nowrap"},domain:{className:"nowrap"},expires:{className:"nowrap"},last_changed:{className:"nowrap"}})],J=[{key:"overview",label:"Fleet"},{key:"instances",label:"Instances & domains",count:t.instances.length},{key:"components",label:"Components & versions",count:t.components.length+t.hosts.length},{key:"certificates",label:"Certificates",count:t.certificates.length},{key:"passwords",label:"Passwords",count:t.passwords.length},{key:"inventory",label:"Adapters & inventory",count:t.adapters.length+t.inventory.length},{key:"findings",label:"Findings",count:t.checks.length}],Z=[["VCF Operations",s.jsxs(s.Fragment,{children:[s.jsx("b",{children:p.ops_server})," · ",p.version??"?"," · node ",s.jsx(x,{v:p.node_status})]})],["Fleet Lifecycle",s.jsxs(s.Fragment,{children:[p.fleet_version??"–",p.fleet_address?s.jsxs("span",{className:"muted",children:[" · ",p.fleet_address]}):null,p.fleet_up===!1?s.jsxs(s.Fragment,{children:[" · ",s.jsx(a,{status:"critical",text:"down"})]}):p.fleet_errors?s.jsxs(s.Fragment,{children:[" · ",s.jsx(a,{status:"high",text:"errors"})]}):null]})],["Adapter instances",t.adapters.length?s.jsxs(s.Fragment,{children:[l(t.adapters.length),i.adapter_problems?s.jsxs(s.Fragment,{children:[" · ",s.jsx(a,{status:"medium",text:`${i.adapter_problems} reporting a problem`})]}):s.jsx("span",{className:"muted",children:" · all collecting"})]}):s.jsx("span",{className:"muted",children:"–"})],["Upgrades offered",p.available_targets||s.jsx("span",{className:"muted",children:"none"})],["Target release (project)",s.jsxs(s.Fragment,{children:["VCF ",v," ",s.jsx($,{to:`/p/${d}/settings`,className:"muted",children:"change"})]})],["Exported",s.jsxs(s.Fragment,{children:[oe(p.exported_at)," ",s.jsxs("span",{className:"muted",children:["· VEAT-Collector ",p.collector_version??"?",p.anonymized?" · anonymized":""]})]})],["Warning windows",`certificates ${p.cert_warn_days??30} days · passwords ${p.password_warn_days??14} days`],["Account roles",p.roles||"–"]];return s.jsxs("div",{className:"page",children:[s.jsx(L,{title:"VCF Operations",sub:"The VCF fleet as VCF Operations sees it: instances and domains, deployed components and their versions, management services, certificates and passwords.",children:s.jsxs($,{className:"btn",to:`/p/${d}/topology?view=vcf`,children:[s.jsx(H,{name:"topology"})," Fleet topology"]})}),s.jsxs("div",{className:"stack",children:[s.jsxs("div",{className:"grid g4",children:[s.jsx(F,{label:"VCF instances",value:l(i.instances),foot:`${h(i.domains_configured,"domain")} configured of ${l(i.domains)} · ${l(i.mgmt_domains)} management`}),s.jsx(F,{label:"vCenter exports",value:`${l(i.domains_linked)} / ${l(i.domains_configured)}`,unit:"domains",foot:i.domains_linked?`${h(i.clusters,"cluster")} · ${h(i.hosts_vc,"host")}`:i.hosts?`None yet · ${h(i.clusters_ops,"cluster")} and ${h(i.hosts,"ESX host")} from VCF Operations`:"No domain vCenter imported yet"}),s.jsx(F,{label:`Behind VCF ${v}`,value:l(i.components_behind),unit:`of ${l(i.components)} components`,foot:[i.hosts_behind?`${h(i.hosts_behind,"ESX host")} behind`:null,i.components_not_running?`${h(i.components_not_running,"component")} not running or red`:"No component down"].filter(Boolean).join(" · ")}),s.jsx(F,{label:"Certificates & passwords",value:l(i.certs_expired+i.pw_expired),unit:"expired",foot:`${h(i.certs_expiring,"certificate")} and ${h(i.pw_expiring,"password")} expiring`})]}),s.jsx(le,{tabs:J,value:m,onChange:R}),i.stale_import>0&&s.jsxs(w,{kind:"warn",children:["This VCF Operations export was imported by an older VEAT that did not know all of its columns (VEAT Collector 1.10.1 added adapter instances, appliances, ESX hosts and their health). Import it again under ",s.jsx($,{to:`/p/${d}/sources`,children:"Data sources"})," to see them."]}),p.fleet_errors&&m==="overview"&&s.jsxs(w,{kind:"warn",children:["Fleet Lifecycle answered with errors, so the export has no release list, SDDC Lifecycle details or backup settings; versions are compared with the release number. ",String(p.fleet_errors)]}),m==="overview"&&s.jsxs("div",{className:"grid g2",children:[s.jsx(u,{title:"Fleet",children:s.jsx("dl",{className:"facts",children:Z.map(([e,n])=>s.jsxs(g.Fragment,{children:[s.jsx("dt",{children:e}),s.jsx("dd",{children:n})]},e))})}),s.jsx(u,{title:"Needs attention",hint:"The most severe findings; all of them under Findings",children:t.checks.some(e=>["critical","high"].includes(e.severity))?s.jsx("div",{className:"attn-list",children:t.checks.filter(e=>["critical","high"].includes(e.severity)).slice(0,10).map((e,n)=>s.jsxs("div",{children:[s.jsx(a,{status:e.severity}),s.jsx("span",{children:e.detail})]},n))}):s.jsx("span",{className:"muted",children:"Nothing critical or high."})}),s.jsx(u,{title:"VCF Operations services",flush:!0,children:s.jsx(c,{rows:t.node_services,cols:[{key:"service",label:"Service",render:e=>s.jsx("b",{children:e.service})},{key:"health",label:"Health",render:e=>s.jsx(x,{v:e.health})},{key:"details",label:"Details"},{key:"uptime_hours",label:"Uptime (h)",num:!0,render:e=>l(e.uptime_hours)}],rowKey:e=>e.service,csv:"vcf-operations-services"})}),s.jsx(u,{title:"Management services",hint:"Fleet-level and instance-level services and the endpoint VCF Operations knows for each",flush:!0,children:s.jsx(c,{rows:t.services,cols:r(`service:Service:b
instance:Instance
version:Version
health:Health
cert_days:Certificate days left:int`,{instance:{className:"nowrap",render:e=>e.instance||s.jsx("span",{className:"muted",children:"fleet"})},health:{render:e=>e.health?s.jsx(x,{v:e.health}):e.status?s.jsx(x,{v:e.status}):s.jsx("span",{className:"muted",children:"–"})},version:{className:"nowrap",render:e=>s.jsx("span",{title:e.version,children:y(e.version)})}}),rowKey:(e,n)=>`${e.service}|${n}`,csv:"vcf-management-services-summary"})})]}),m==="instances"&&s.jsxs(s.Fragment,{children:[s.jsx(u,{title:"VCF instances",flush:!0,children:s.jsx(c,{rows:t.instances,cols:z,rowKey:e=>`${e.source_id}|${e.instance}`,csv:"vcf-instances"})}),s.jsx(u,{title:"Domains",hint:"Each domain's vCenter is matched to a vCenter export in this project by name",flush:!0,children:s.jsx(c,{rows:t.domains,cols:W,rowKey:e=>`${e.source_id}|${e.domain_id}`,csv:"vcf-domains",search:!0})})]}),m==="components"&&s.jsxs(u,{title:"Deployed components",hint:U?`Versions against VCF ${v} by release number (Fleet Lifecycle gave no release list)`:`Versions against the bill of materials of VCF ${v} (Fleet Lifecycle's release list)`,actions:s.jsx(C,{value:_,onChange:P,options:[{key:"components",label:`Components (${t.components.length})`},...t.hosts.length?[{key:"hosts",label:`ESX hosts (${t.hosts.length})`}]:[],{key:"nodes",label:`Nodes (${t.nodes.length})`},{key:"services",label:`Services (${t.services.length})`},{key:"releases",label:"Releases"}]}),flush:!0,children:[_==="components"&&s.jsxs(s.Fragment,{children:[O.length>0&&s.jsx("div",{style:{padding:"10px 14px 0"},children:s.jsxs(w,{kind:"warn",children:[h(O.length,"component")," run an older version than VCF ",v,". Upgrade the fleet first (VCF Operations, Fleet Lifecycle and the fleet components), then each instance."]})}),s.jsx(c,{rows:t.components,cols:Q,rowKey:(e,n)=>`${e.source_id}|${e.component_id??e.component}|${e.fqdn}|${n}`,csv:"vcf-components",search:!0,onRow:e=>b(String(e.component),e,`${e.scope??""} ${e.role==="appliance"?"appliance":"component"}${e.instance?` · ${e.instance}`:""}`)})]}),_==="hosts"&&s.jsxs(s.Fragment,{children:[T.length>0&&s.jsx("div",{style:{padding:"10px 14px 0"},children:s.jsxs(w,{kind:"warn",children:[h(T.length,"ESX host")," run an older version than VCF ",v,"; they are upgraded with their domain, after the fleet and the instance's components."]})}),s.jsx(c,{rows:t.hosts,cols:[...r(`fqdn:ESX host:b
instance:Instance
domain:Domain
cluster:Cluster`,{instance:{className:"nowrap"},domain:{className:"nowrap"}}),{key:"version",label:"Version",className:"nowrap",render:e=>s.jsx("span",{title:e.version,children:y(e.version)})},{key:"bom_version",label:`VCF ${v}`,className:"nowrap",value:e=>e.bom_version??e.target_release,render:e=>e.behind?s.jsx(a,{status:"medium",text:`behind · ${y(e.bom_version??e.target_release)}`}):e.behind===!1?s.jsx(a,{status:"ready",text:"current"}):s.jsx("span",{className:"muted",children:"–"})},{key:"status",label:"State",render:e=>String(e.status??"connected").toLowerCase().startsWith("connected")?/inmaintenance/i.test(String(e.status??""))?s.jsx(a,{status:"medium",text:e.status}):e.status??"–":s.jsx(a,{status:"high",text:e.status})},{key:"health",label:"Health",render:e=>s.jsx(x,{v:e.health})}],rowKey:(e,n)=>`${e.fqdn}|${n}`,csv:"vcf-esx-hosts",search:!0})]}),_==="nodes"&&s.jsx(c,{rows:t.nodes,cols:r(`component:Component:b
node:Node
instance:Instance
node_type:Node type
fqdn:FQDN
ip:IP address
version:Version
status:Status`,{status:{render:e=>e.status&&!["running","healthy","ok","ready","active"].includes(String(e.status).toLowerCase())?s.jsx(a,{status:"medium",text:e.status}):e.status}}),rowKey:(e,n)=>`${e.component}|${e.node}|${n}`,csv:"vcf-component-nodes",search:!0}),_==="services"&&s.jsx(c,{rows:t.services,cols:r(`service:Service:b
scope:Scope
instance:Instance
version:Version
health:Health
-collection_status:Collection status
status:Status
fqdn:FQDN
runtime:VCF Services Runtime
-cluster_type:Cluster type
-parts:Parts
registered:Registered in VCF Operations:bool
endpoint:Endpoint
cert_days:Certificate days left:int
-cert_subject:Certificate subject
-cert_expires:Certificate expires:date
-source:Source`,{health:{render:e=>s.jsx(x,{v:e.health})},version:{className:"nowrap",render:e=>s.jsx("span",{title:e.version,children:y(e.version)})}}),rowKey:(e,n)=>`${e.service}|${n}`,csv:"vcf-management-services",search:!0}),_==="releases"&&s.jsx(c,{rows:t.releases,cols:r(`release:VCF release:b
component:Component
type:Type
lifecycle_by:Lifecycle by
versions:Versions`),rowKey:(e,n)=>`${e.release}|${e.type}|${n}`,csv:"vcf-release-versions",search:!0})]}),m==="certificates"&&s.jsx(u,{title:"Certificates",hint:"Every fleet-managed certificate, soonest expiry first",actions:s.jsx(C,{value:S,onChange:M,options:[{key:"bad",label:`Expired, expiring or failing (${D.length})`},{key:"all",label:`All (${t.certificates.length})`},{key:"cas",label:`Certificate authorities (${t.authorities.length})`}]}),flush:!0,children:S==="cas"?s.jsx(c,{rows:t.authorities,cols:r(`type:Type:b
server_url:Server URL
template:Template
auth:Authentication
common_name:Common name
organization:Organization
-country:Country
client_cn:Client certificate CN
client_expires:Client certificate expires:date`),rowKey:(e,n)=>`${e.type}|${n}`,csv:"vcf-certificate-authorities"}):s.jsx(c,{rows:S==="bad"?D:t.certificates,cols:G,rowKey:(e,n)=>`${e.appliance_fqdn}|${e.issued_to_cn}|${n}`,csv:"vcf-certificates",search:!0,onRow:e=>b(String(e.appliance_fqdn),e,"Certificate")})}),m==="passwords"&&s.jsxs(u,{title:"Password accounts",hint:"Every fleet-managed account, soonest expiry first; the passwords themselves are never collected",actions:s.jsx(C,{value:f,onChange:q,options:[{key:"bad",label:`Expired or expiring (${A.length})`},{key:"all",label:`All (${t.passwords.length})`},{key:"policies",label:`Policies (${t.policies.length})`},{key:"compliance",label:`Compliance (${t.compliance.length+t.policy_components.length})`}]}),flush:!0,children:[(f==="bad"||f==="all")&&s.jsx(c,{rows:f==="bad"?A:t.passwords,cols:Y,rowKey:(e,n)=>`${e.appliance_fqdn}|${e.user}|${n}`,csv:"vcf-passwords",search:!0}),f==="policies"&&s.jsx(c,{rows:t.policies,cols:r(`policy:Policy:b
fleet_wide:Fleet-wide:bool
min_length:Minimum length:int
history:History:int
expiration_days:Expiration (days):int
warning_days:Warning (days):int
lockout_failures:Lockout after failures:int
updated:Updated:date`),rowKey:e=>String(e.policy_id??e.policy),csv:"vcf-password-policies"}),f==="compliance"&&s.jsxs(s.Fragment,{children:[s.jsx(c,{rows:t.compliance,cols:r(`level:Level
component_group:Component group:b
policy:Policy
compliance:Compliance
checked:Checked:date`,{compliance:{render:e=>s.jsx(a,{status:e.compliance==="COMPLIANT"?"ready":"medium",text:String(e.compliance).replace(/_/g," ").toLowerCase()})}}),rowKey:(e,n)=>`${e.component_group}|${n}`,csv:"vcf-password-compliance"}),s.jsx(c,{rows:t.policy_components,cols:r(`component:Component
resource:Resource:b
fqdn:FQDN
compliance:Compliance
current:Current constraints
desired:Desired constraints`,{compliance:{render:e=>s.jsx(a,{status:e.compliance==="COMPLIANT"?"ready":"medium",text:String(e.compliance).replace(/_/g," ").toLowerCase()})}}),rowKey:(e,n)=>`${e.resource}|${n}`,csv:"vcf-password-policy-components"})]})]}),m==="inventory"&&s.jsxs(u,{title:j==="adapters"?"Adapter instances":"VCF inventory",hint:j==="adapters"?"What VCF Operations monitors and whether each adapter collects":"The resources of the VCF related adapters in VCF Operations; their properties are under Inventory › VCF Operations",actions:s.jsx(C,{value:j,onChange:B,options:[{key:"adapters",label:`Adapter instances (${t.adapters.length})`},{key:"inventory",label:`Inventory (${t.inventory.length})`}]}),flush:!0,children:[j==="adapters"&&s.jsxs(s.Fragment,{children:[I.length>0&&s.jsx("div",{style:{padding:"10px 14px 0"},children:s.jsxs(w,{kind:"warn",children:[h(I.length,"adapter instance")," report a problem or stopped collecting: what they monitor is missing or stale in VCF Operations."]})}),s.jsx(c,{rows:t.adapters,cols:r(`adapter_type:Adapter type
name:Name:b
target:Target
instance:Instance
-last_collected:Last collected:date
minutes:Minutes since collection:int
-resources:Resources collected:int
-metrics:Metrics collected:int
message:Message
-collector:Collector
-adapter_kind:Adapter kind`,{message:{className:"wrap",render:e=>e.problem?s.jsxs(s.Fragment,{children:[s.jsx(a,{status:"medium",text:"problem"})," ",e.message]}):e.stale?s.jsx(a,{status:"low",text:"not collecting for a day"}):s.jsx("span",{className:"muted",children:"–"})}}),rowKey:(e,n)=>`${e.adapter_id??e.name}|${n}`,csv:"vcf-adapter-instances",search:!0})]}),j==="inventory"&&s.jsx(c,{rows:t.inventory,cols:r(`resource_kind:Resource kind
name:Name:b
health:Health
health_score:Health score:num
state:State
collection_status:Collection status
integration:Adapter instance
-identifiers:Identifiers
-adapter_kind:Adapter kind
created:Created:date`,{health:{render:e=>s.jsx(x,{v:e.health})}}),rowKey:(e,n)=>`${e.resource_kind}|${e.name}|${n}`,csv:"vcf-inventory",search:!0})]}),m==="findings"&&s.jsx(u,{title:"Findings",hint:V==="veat"?"VEAT's VCF Operations checks; they are also under Health findings":"What VEAT Collector reported (vcfopsHealth)",actions:s.jsx(C,{value:V,onChange:X,options:[{key:"veat",label:`VEAT checks (${t.checks.length})`},{key:"collector",label:`Collector health (${t.health.length})`}]}),flush:!0,children:V==="veat"?s.jsx(xe,{rows:t.checks,csv:"vcf-operations-findings"}):s.jsx(c,{rows:t.health,cols:r(`kind:Kind
name:Name:b
instance:Instance
message:Message`),rowKey:(e,n)=>`${n}`,csv:"vcf-operations-collector-health",search:!0})})]}),k&&s.jsx(ce,{title:k.title,sub:k.sub,onClose:()=>E(null),children:s.jsx(he,{row:k.row,skip:pe,labels:de})})]})}function fe(){return s.jsx(se,{children:s.jsx(ve,{})})}export{fe as default};

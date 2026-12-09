import{l as f,j as e,I as F,N as q,D as u,u as X,b as Y,P as L,Z as le,c as A,L as Z,f as J,T as N,w as k,i as b,B as T,R as Q,C as d,e as V,H as ce,E as de,v as me,_ as ee,G as se,A as ue}from"./index-B6Pzaq1z.js";import{M as pe}from"./charts-CNMqwTrj.js";const E=214,B=40,U=70,ge=10,W=34;function te(i,n){const l=new Set;for(const p of[...i.nodes].sort((t,v)=>t.col-v.col))(!p.parents||p.parents.some(t=>l.has(t)&&n.has(t)))&&l.add(p.id);return l}function he({graph:i,expanded:n,onToggle:l,selected:p,onSelect:t,icons:v,ariaLabel:c}){const[o,m]=f.useState(null),h=f.useMemo(()=>{const r=te(i,n),y=i.links.filter(_=>r.has(_.from)&&r.has(_.to)),w=new Map,$=new Map;for(const _ of y)w.set(_.to,[...w.get(_.to)??[],_.from]),$.set(_.from,[...$.get(_.from)??[],_.to]);const C=i.nodes.filter(_=>r.has(_.id)),j=[...new Set(C.map(_=>_.col))].sort((_,z)=>_-z),D=new Map(j.map((_,z)=>[_,z*(E+B)])),I=new Map;let R=W;for(const _ of j){const z=C.filter(P=>P.col===_).map((P,M)=>{const H=(w.get(P.id)??[]).map(G=>I.get(G)?.y).filter(G=>G!==void 0);return{n:P,i:M,k:H.length?Math.min(...H):Number.POSITIVE_INFINITY}});z.sort((P,M)=>P.k-M.k||P.i-M.i);let O=W;for(const{n:P,k:M}of z)O=Math.max(O,Number.isFinite(M)?M:O),I.set(P.id,{x:D.get(_)??0,y:O}),O+=U+ge;R=Math.max(R,O)}return{shown:C,links:y,incoming:w,outgoing:$,cols:j,colX:D,pos:I,width:Math.max(E,j.length*(E+B)-B),height:R}},[i,n]),a=f.useRef(null),s=f.useRef(h.cols.length);f.useEffect(()=>{h.cols.length>s.current&&a.current&&a.current.scrollTo({left:a.current.scrollWidth,behavior:"smooth"}),s.current=h.cols.length},[h.cols.length]);const x=o??p??null,S=f.useMemo(()=>{if(!x||!h.pos.has(x))return null;const r=new Set([x]),y=(w,$)=>{const C=[w];for(;C.length;){const j=C.pop();for(const D of $.get(j)??[])r.has(D)||(r.add(D),C.push(D))}};return y(x,h.incoming),y(x,h.outgoing),r},[x,h]),K=f.useMemo(()=>{const r=new Map;for(const y of i.nodes)for(const w of y.parents??[])r.set(w,(r.get(w)??0)+1);return r},[i]);return e.jsx("div",{className:"tg-wrap",role:"group","aria-label":c,ref:a,children:e.jsxs("div",{className:"tg",style:{width:h.width,height:h.height},children:[h.cols.map(r=>e.jsx("div",{className:"tg-col",style:{left:h.colX.get(r),width:E},children:i.columns[r]},r)),e.jsx("svg",{className:"tg-links",width:h.width,height:h.height,"aria-hidden":"true",children:h.links.map(r=>{const y=h.pos.get(r.from),w=h.pos.get(r.to);if(!y||!w)return null;const $=y.x+E,C=y.y+U/2,j=w.x,D=w.y+U/2,I=($+j)/2,R=S?S.has(r.from)&&S.has(r.to):!1;return e.jsx("path",{d:`M${$},${C} C${I},${C} ${I},${D} ${j},${D}`,className:R?"hl":S?"fade":void 0},`${r.from}>${r.to}`)})}),h.shown.map(r=>{const y=h.pos.get(r.id);if(!y)return null;const w=n.has(r.id),$=K.get(r.id)??0,C=["tg-node",`k-${r.kind}`,r.tone?`t-${r.tone}`:"",p===r.id?"sel":"",S&&!S.has(r.id)?"fade":""].filter(Boolean).join(" ");return e.jsxs("div",{className:C,style:{left:y.x,top:y.y,width:E,height:U},role:"button",tabIndex:0,onClick:()=>t(r),onKeyDown:j=>{(j.key==="Enter"||j.key===" ")&&(j.preventDefault(),t(r))},onMouseEnter:()=>m(r.id),onMouseLeave:()=>m(null),title:r.label,children:[e.jsxs("div",{className:"tg-l",children:[e.jsx(F,{name:v[r.kind]??"details"}),e.jsx("b",{children:r.label}),$>0&&e.jsxs("button",{className:"tg-x",type:"button","aria-expanded":w,"aria-label":`${w?"Collapse":"Expand"} ${r.label}`,onClick:j=>{j.stopPropagation(),l(r.id)},children:[e.jsx(F,{name:w?"minus":"plus",size:12}),!w&&e.jsx("span",{children:$})]})]}),r.sub&&e.jsx("div",{className:"tg-s",children:r.sub}),r.badges&&r.badges.length>0&&e.jsx("div",{className:"tg-b",children:r.badges.map(j=>e.jsx("span",{children:j},j))})]},r.id)})]})})}function g(i,n={}){return i.split(`
`).map(l=>l.trim()).filter(Boolean).map(l=>{const p=l.startsWith("-"),[t,v,c="text"]=l.replace(/^-/,"").split(":"),o=["int","num","mib","mhz","pct"].includes(c);return{...{key:t,label:v,hidden:p,num:o,className:c==="mono"?"mono":c==="list"?"":void 0,render:h=>{const a=h[t];return a==null||a===""||Array.isArray(a)&&!a.length?e.jsx("span",{className:"muted",children:"–"}):c==="b"?e.jsx("b",{children:String(a)}):c==="list"?e.jsx("div",{className:"list-cell",children:(Array.isArray(a)?a:String(a).split(",")).slice(0,6).join(", ")}):ee(a,c==="mono"?"text":c)}},...n[t]??{}}})}const re={blocked:"Blocked",remediate:"Remediate first",review:"Review",ready:"Ready"},oe=({v:i})=>e.jsx(V,{status:i,text:re[i]??i}),ne={tool:"ready",partial:"review",verify:"low",rebuild:"remediate",none:"blocked"},ve=({how:i,text:n})=>e.jsx(V,{status:ne[i]??"na",text:n}),be={provider_gateway:"network-globe",edge:"router",vdc_group:"layers",vdc:"data-cluster",net_routed:"network-switch",net_isolated:"lock",net_imported:"connect",net_direct:"connect",vapp:"applications",vm:"vm",external_connection:"network-globe",transit_gateway:"router",vpc:"cloud-network",subnet:"network-switch",namespace:"namespace"},xe={ip:"IP",ips:"IPs",nsx:"NSX",cidr:"CIDR",bgp:"BGP",nat:"NAT",snat:"SNAT",dnat:"DNAT",fw:"firewall",dns:"DNS",dhcp:"DHCP",vdc:"VDC",vdcs:"VDCs",pvdc:"Provider VDC",pvdcs:"Provider VDCs",lb:"LB",vm:"VM",vms:"VMs",vcpu:"vCPU",vcpus:"vCPUs",os:"OS",url:"URL",uuid:"UUID",moref:"MoRef",vc:"vCenter",hw:"HW",ipsec:"IPsec",tgw:"TGW",vpc:"VPC",vpcs:"VPCs",gib:"GiB",ghz:"GHz",mhz:"MHz",pct:"%",as:"AS",vapp:"vApp",vapps:"vApps",org:"organization",ns:"namespace"};function ye({row:i,skip:n=[]}){const l=new Set(["source_id","id","net_id","net_ids","detail","vcd_server",...n]),p=Object.entries(i).filter(([c,o])=>!l.has(c)&&o!==null&&o!==void 0&&o!==""&&!(Array.isArray(o)&&!o.length)&&(typeof o!="object"||Array.isArray(o))),t=(c,o)=>typeof o=="boolean"?o?"Yes":"No":Array.isArray(o)?o.join(", "):/_mib$/.test(c)?se(o):/(created|updated|valid_from|valid_until|build_date)$/.test(c)?J(o):typeof o=="number"?b(o):String(o),v=c=>{const o=c.split("_").filter(m=>m!=="mib").map(m=>xe[m]??m).join(" ");return o.charAt(0).toUpperCase()+o.slice(1)};return e.jsx("dl",{className:"facts",children:p.map(([c,o])=>e.jsxs(f.Fragment,{children:[e.jsx("dt",{children:v(c)}),e.jsx("dd",{children:t(c,o)})]},c))})}function ie({rows:i,csv:n,showOrg:l}){const p=[{key:"readiness",label:"Impact",value:t=>({blocker:0,remediate:1,review:2})[t.readiness]??3,csv:t=>t.readiness,render:t=>e.jsx(V,{status:t.readiness})},{key:"title",label:"Check",className:"",render:t=>e.jsx("b",{children:t.title})},...l?[{key:"org",label:"Organization",render:t=>t.org??e.jsx("span",{className:"muted",children:"provider-wide"})}]:[],{key:"object",label:"Object",render:t=>e.jsxs(e.Fragment,{children:[t.object," ",e.jsxs("span",{className:"muted",children:["· ",String(t.object_type).replace(/^vcd_/,"").replace(/_/g," ")]})]})},{key:"detail",label:"Detail",className:""},{key:"recommendation",label:"What to do",className:"",hidden:!0},{key:"reference",label:"Reference",render:t=>t.reference?e.jsxs("a",{href:t.reference,target:"_blank",rel:"noopener",children:["Source ",e.jsx(F,{name:"external",size:12})]}):"–",csv:t=>t.reference},{key:"rule_id",label:"Rule",hidden:!0}];return e.jsx(u,{rows:i,cols:p,rowKey:(t,v)=>`${t.rule_id}|${t.object}|${v}`,csv:n,search:!0,empty:"No migration check applies.",initialSort:{key:"readiness",dir:"asc"}})}function _e(){const i=X(),{data:n,error:l}=Y("cloud-director"),[p,t]=f.useState("orgs");if(l)return e.jsxs("div",{className:"page",style:{maxWidth:900},children:[e.jsx(L,{title:"VMware Cloud Director"}),e.jsxs(le,{title:"No Cloud Director export in this project",children:["Collect the Cloud Director with VEAT Collector 1.8 or later (",e.jsx("span",{className:"mono",children:"collect --source vcd"}),", or Source › Cloud Director on its web page) and import the ",e.jsx("span",{className:"mono",children:"VEAT-Collector_vcd_export_…xlsx"})," workbook under"," ",e.jsx(A,{to:`/p/${i}/sources`,children:"Data sources"}),", together with the exports of the vCenters it manages."]})]});if(!n)return e.jsx(Z,{what:"Cloud Director"});const v=n.totals,c=n.sites[0]??{},o=n.orgs.reduce((s,x)=>({...s,[x.verdict]:(s[x.verdict]??0)+1}),{}),m=s=>`/p/${i}/cloud-director/org/${s.source_id}/${encodeURIComponent(s.name)}`,h=[{key:"name",label:"Organization",render:s=>e.jsx(A,{to:m(s),children:e.jsx("b",{children:s.name})})},{key:"display_name",label:"Display name"},{key:"vdcs",label:"Org VDCs",num:!0},{key:"vapps",label:"vApps",num:!0},{key:"vms",label:"VMs",num:!0,render:s=>e.jsxs(e.Fragment,{children:[b(s.vms)," ",e.jsxs("span",{className:"muted",children:["· ",b(s.vms_on)," on"]})]})},{key:"edges",label:"Edge gateways",num:!0},{key:"networks",label:"Networks",value:s=>s.networks,render:s=>e.jsxs(e.Fragment,{children:[b(s.networks),s.isolated_nets||s.imported_nets?e.jsxs("span",{className:"muted",children:[" · ",[s.isolated_nets?`${s.isolated_nets} isolated`:"",s.imported_nets?`${s.imported_nets} imported`:""].filter(Boolean).join(", ")]}):null]})},{key:"idps",label:"Identity",render:s=>(s.idps??[]).map(x=>x==="INTEGRATED"?"local":x.toLowerCase()).join(", ")||"–",csv:s=>(s.idps??[]).join("; ")},{key:"verdict",label:"VCF Automation migration",value:s=>["blocked","remediate","review","ready"].indexOf(s.verdict),csv:s=>s.verdict,render:s=>e.jsxs(e.Fragment,{children:[e.jsx(oe,{v:s.verdict})," ",e.jsx("span",{className:"muted",children:[s.blockers&&`${s.blockers} blocker`,s.remediations&&`${s.remediations} remediate`,s.reviews&&`${s.reviews} review`].filter(Boolean).join(" · ")})]})},{key:"vcpu_on",label:"vCPU on",hidden:!0},{key:"mem_on_mib",label:"Memory on MiB",hidden:!0},{key:"pvdcs",label:"Provider VDCs",hidden:!0,csv:s=>(s.pvdcs??[]).join("; ")}],a=[{key:"orgs",label:"Organizations",count:n.orgs.length},{key:"provider",label:"Compute & storage",count:n.pvdcs.length},{key:"networking",label:"Networking",count:n.provider_gateways.length},{key:"policies",label:"Policies & roles",count:n.compute_policies.length},{key:"platform",label:"Cells, certificates & plug-ins",count:n.cells.length},{key:"migration",label:"Migration to VCF Automation",count:n.org_checks.length},{key:"health",label:"Health",count:n.health.length}];return e.jsxs("div",{className:"page",children:[e.jsx(L,{title:"VMware Cloud Director",sub:e.jsxs(e.Fragment,{children:["From the VEAT Collector Cloud Director export",n.sites.length>1?"s":"",": ",n.sites.map(s=>`${s.site??s.server} (Cloud Director ${s.version}, collected ${J(s.exported_at)})`).join("; "),". Select an organization for its tenant topology and its VCF Automation counterpart."]})}),e.jsxs("div",{className:"stack",children:[e.jsxs("div",{className:"grid gauto",children:[e.jsx(N,{label:"Cloud Director",value:c.version??"–",foot:`${k(n.cells.length,"cell")} · API ${c.api_version??"?"}`}),e.jsx(N,{label:"Organizations",value:b(v.orgs),foot:`${k(v.vdcs,"Org VDC")} on ${k(v.pvdcs,"Provider VDC")}`}),e.jsx(N,{label:"VMs",value:b(v.vms),foot:`${b(v.vms_on)} powered on · ${b(v.vapps)} vApps · ${b(v.vms_matched)} matched in vCenter exports`}),e.jsx(N,{label:"Networking",value:b(v.edges),unit:"edge gateways",foot:`${k(v.networks,"Org VDC network")} · ${k(v.provider_gateways,"provider gateway")}`}),e.jsx(N,{label:"VCF Automation migration",value:o.blocked?`${b(o.blocked)} blocked`:o.remediate?`${b(o.remediate)} to remediate`:"No blocker",foot:`${k(n.orgs.length,"organization")}: ${Object.entries(o).map(([s,x])=>`${x} ${re[s]?.toLowerCase()??s}`).join(", ")}`})]}),n.checks.some(s=>s.readiness==="blocker")&&e.jsxs(T,{kind:"crit",children:[n.checks.filter(s=>s.readiness==="blocker").map(s=>s.detail).join(" ")," ",e.jsx("button",{className:"link",onClick:()=>t("migration"),children:"Migration to VCF Automation"})]}),e.jsx(Q,{value:p,onChange:t,tabs:a}),p==="orgs"&&e.jsx(d,{title:"Organizations",hint:"Open an organization for its tenant topology, objects and VCF Automation counterpart",flush:!0,children:e.jsx(u,{rows:n.orgs,cols:h,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-organizations",search:!0})}),p==="provider"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"vCenters",hint:"Registered in Cloud Director; 'Imported as' is the vCenter export VEAT matched it to (by URL, name or instance UUID)",flush:!0,children:e.jsx(u,{rows:n.vcenters,csv:"cloud-director-vcenters",rowKey:s=>`${s.source_id}|${s.name}`,cols:g(`
                name:vCenter:b
                version:Version
                imported_as:Imported as
                listener_state:Listener
                cluster_health:Cluster health
                clusters:Clusters:int
                vms:VMs:int
                cpu_total_mhz:CPU:mhz
                mem_total_mib:Memory:mib
                -url:URL
                -uuid:UUID
                -nsxv_manager:NSX-V Manager`,{imported_as:{render:s=>s.imported_as?s.imported_as:e.jsx("span",{className:"muted",children:"not imported"})}})})}),e.jsx(d,{title:"Provider VDCs",hint:"Each becomes a region in VCF Automation",flush:!0,children:e.jsx(u,{rows:n.pvdcs,csv:"cloud-director-provider-vdcs",rowKey:s=>`${s.source_id}|${s.name}`,cols:g(`
                name:Provider VDC:b
                vcenter:vCenter
                status:Status
                network_provider:Network
                vdcs:Org VDCs:int
                orgs:Organizations:list
                cpu_used_mhz:CPU used:mhz
                cpu_limit_mhz:CPU capacity:mhz
                mem_used_mib:Memory used:mib
                mem_limit_mib:Memory capacity:mib
                storage_used_mib:Storage used:mib
                storage_limit_mib:Storage capacity:mib
                -datastores:Datastores:int
                -k8s:Kubernetes:bool
                -gpu:GPU:bool`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"NSX Managers",flush:!0,children:e.jsx(u,{rows:n.nsx,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-nsx-managers",cols:g(`
                  name:NSX Manager:b
                  deployment_type:Type
                  url:URL:mono`)})}),e.jsx(d,{title:"Provider VDC storage policies",flush:!0,children:e.jsx(u,{rows:n.pvdc_storage,rowKey:s=>`${s.source_id}|${s.pvdc}|${s.name}`,csv:"cloud-director-pvdc-storage-policies",cols:g(`
                  name:Storage policy:b
                  pvdc:Provider VDC
                  used_mib:Used:mib
                  total_mib:Total:mib
                  -allocated_mib:Allocated:mib
                  -iops_limiting:IOPS limiting:bool`)})})]}),e.jsx(d,{title:"Datastores",flush:!0,children:e.jsx(u,{rows:n.datastores,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-datastores",search:!0,cols:g(`
                name:Datastore:b
                vcenter:vCenter
                type:Type
                capacity_mib:Capacity:mib
                used_mib:Used:mib
                free_pct:Free:pct
                provisioned_mib:Provisioned:mib
                pvdcs:Provider VDCs:int`,{free_pct:{render:s=>e.jsx(pe,{value:100-(s.free_pct??0),warn:85,crit:90,text:`${ee(s.free_pct,"pct")} free`})}})})}),e.jsx(d,{title:"Hosts",flush:!0,children:e.jsx(u,{rows:n.hosts,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-hosts",search:!0,cols:g(`
                name:Host:b
                vcenter:vCenter
                version:ESX
                connection_state:Connection
                maintenance:Maintenance:bool
                vms:VMs:int
                -hung:Hung:bool`)})})]}),p==="networking"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"Provider gateways",hint:"External networks backed by a Tier-0 or VRF; each becomes an external connection in VCF Automation",flush:!0,children:e.jsx(u,{rows:n.provider_gateways,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-provider-gateways",cols:g(`
                name:Provider gateway:b
                backing_kind:Backing
                backing:Tier-0 / segment
                gateway_cidr:Gateway CIDR:mono
                dedicated_org:Dedicated to
                ip_spaces:IP Spaces:bool
                edges:Edge gateways:int
                orgs:Organizations:list
                -ip_ranges:IP ranges
                -used_ips:Used IPs:int
                -total_ips:Total IPs:int`)})}),e.jsx(d,{title:"IP Spaces",hint:"Public and shared-services spaces become external IP blocks; private spaces become private VPC or TGW blocks",flush:!0,children:e.jsx(u,{rows:n.ip_spaces,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-ip-spaces",cols:g(`
                name:IP Space:b
                type:Type
                org:Organization
                internal_scopes:Internal scopes:mono
                external_scope:External scope:mono
                fip_allocated:Floating IPs allocated:int
                fip_total:Floating IPs:int
                prefixes_allocated:Prefixes allocated:int
                route_adv:Route advertisement:bool
                -ip_ranges:IP ranges:mono
                -prefixes:Prefixes:mono`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"Edge clusters",flush:!0,children:e.jsx(u,{rows:n.edge_clusters,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-edge-clusters",cols:g(`
                  name:Edge cluster:b
                  nodes:Nodes:int
                  edges:Edge gateways:int
                  avg_cpu_pct:CPU:pct
                  avg_mem_pct:Memory:pct
                  -nsx_manager:NSX Manager`)})}),e.jsx(d,{title:"Network pools",flush:!0,children:e.jsx(u,{rows:n.network_pools,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-network-pools",cols:g(`
                  name:Network pool:b
                  type:Type
                  transport_zone:Transport zone
                  network_provider:NSX Manager`)})})]})]}),p==="policies"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"VM policies",hint:"Sizing policies become VM classes; placement policies map to zones",flush:!0,children:e.jsx(u,{rows:n.compute_policies,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-vm-policies",search:!0,cols:g(`
                name:Policy:b
                type:Type
                sizing_only:Sizing only:bool
                vcpus:vCPU:int
                memory_mib:Memory:mib
                cpu_reservation:CPU reservation:num
                mem_reservation:Memory reservation:num
                vgpu_profiles:vGPU profiles
                pvdc_policy:Provider VDC policy
                vdcs:Org VDCs:int`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"Global roles",flush:!0,children:e.jsx(u,{rows:n.global_roles,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-global-roles",cols:g(`
                  name:Role:b
                  tenants:Published to
                  -bundle_key:Bundle key`)})}),e.jsx(d,{title:"Rights bundles",flush:!0,children:e.jsx(u,{rows:n.rights_bundles,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-rights-bundles",cols:g(`
                  name:Rights bundle:b
                  tenants:Published to
                  -description:Description`)})})]})]}),p==="platform"&&e.jsxs(e.Fragment,{children:[e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"Cells",flush:!0,children:e.jsx(u,{rows:n.cells,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-cells",cols:g(`
                  name:Cell:b
                  primary_ip:Primary IP:mono
                  active:Active:bool
                  version:Version`)})}),e.jsx(d,{title:"UI plug-ins",flush:!0,children:e.jsx(u,{rows:n.plugins,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-plugins",cols:g(`
                  name:Plug-in:b
                  vendor:Vendor
                  version:Version
                  enabled:Enabled:bool
                  tenant_scoped:Tenants:bool`)})})]}),e.jsx(d,{title:"Certificates",hint:"Days left when the export was collected",flush:!0,children:e.jsx(u,{rows:n.certificates,rowKey:s=>`${s.source_id}|${s.alias}`,csv:"cloud-director-certificates",cols:g(`
                alias:Alias:b
                subject:Subject
                issuer:Issuer
                valid_until:Valid until:date
                days_left:Days left:int`,{days_left:{render:s=>s.days_left<0?e.jsx(V,{status:"blocked",text:`expired ${-s.days_left} d ago`}):s.days_left<=30?e.jsx(V,{status:"remediate",text:`${s.days_left} d`}):b(s.days_left)}})})}),e.jsx(d,{title:"Provider settings",hint:"General, LDAP and e-mail settings as Cloud Director returns them (secrets are never collected)",flush:!0,children:e.jsx(u,{rows:n.settings,rowKey:(s,x)=>`${s.source_id}|${x}`,csv:"cloud-director-settings",search:!0,maxHeight:420,cols:g(`
                area:Area
                setting:Setting:mono
                value:Value`)})})]}),p==="migration"&&e.jsxs(e.Fragment,{children:[e.jsx(T,{children:"VCF Automation 9.1 migrates Cloud Director in place with its Migration Tool: provider infrastructure, then each organization's infrastructure, then its workloads. Each organization becomes an All Apps organization. Its Org VDCs become region quotas, its vApps become vSphere Namespaces and its edge gateways become transit gateways. Run the Environment Assessment Tool and request Broadcom's migration guide before planning cut-overs."}),e.jsx(d,{title:"Organizations",hint:"The worst finding decides: provider-wide blockers apply to every organization",flush:!0,children:e.jsx(u,{rows:n.orgs,rowKey:s=>`${s.source_id}|${s.name}`,csv:"vcfa-migration-organizations",cols:[h[0],h[8],{key:"vms",label:"VMs",num:!0},{key:"vapps",label:"vApps → namespaces",num:!0},{key:"edges",label:"Edge gateways → transit gateways",num:!0}]})}),e.jsx(d,{title:"Migration checks",hint:e.jsxs(e.Fragment,{children:["Every finding of the VCF Automation migration checks, also listed under ",e.jsx(A,{to:`/p/${i}/readiness`,children:"VCF 9.1 readiness"})]}),flush:!0,children:e.jsx(ie,{rows:n.org_checks,csv:"vcfa-migration-checks",showOrg:!0})})]}),p==="health"&&e.jsx(d,{title:"Health reported by the collector",hint:e.jsxs(e.Fragment,{children:["VEAT's own Cloud Director checks are under ",e.jsx(A,{to:`/p/${i}/findings`,children:"Health findings"})," (area Cloud Director)"]}),flush:!0,children:e.jsx(u,{rows:n.health,rowKey:(s,x)=>`${s.source_id}|${x}`,csv:"cloud-director-health",search:!0,cols:g(`
              name:Object:b
              kind:Kind
              org:Organization
              message:Message`),empty:"The collector reported nothing."})})]})]})}function Ne(){return e.jsx(q,{children:e.jsx(_e,{})})}function we(i){const[n,l]=f.useState(new Set);return{expanded:n,toggle:v=>l(c=>{const o=new Set(c);return o.has(v)?o.delete(v):o.add(v),o}),all:v=>{if(!i)return;const c=new Set(n);for(const o of[...v].sort()){const m=te(i,c);for(const h of i.nodes)h.col===o-1&&m.has(h.id)&&c.add(h.id);for(const h of i.nodes)if(h.col===o&&h.parents)for(const a of h.parents)m.has(a)&&c.add(a)}l(c)},none:()=>l(new Set)}}function je({node:i,d:n,pid:l,onClose:p}){const t=i.detail??{},v=[],c=[];if(i.kind==="edge"){const o=n.firewall.filter(a=>a.edge===t.name&&a.category==="User"),m=n.nat.filter(a=>a.edge===t.name);m.length&&c.push(e.jsxs("div",{children:[e.jsx("h3",{children:"NAT"}),e.jsx("ul",{className:"objlist",children:m.map((a,s)=>e.jsxs("li",{children:[a.type," ",a.name,": ",a.external_addresses,a.external_port?`:${a.external_port}`:""," → ",a.internal_addresses,a.internal_port?`:${a.internal_port}`:""]},s))})]},"nat")),o.length&&c.push(e.jsxs("div",{children:[e.jsx("h3",{children:"Firewall (user rules)"}),e.jsx("ul",{className:"objlist",children:o.map((a,s)=>e.jsxs("li",{children:[a.ord,". ",a.name,": ",a.action," ",a.direction," ",a.sources," → ",a.destinations," (",a.applications,")",a.ip_protocol!=="IPV4"?` [${a.ip_protocol}]`:""]},s))})]},"fw"));const h=n.ipsec.filter(a=>a.edge===t.name);h.length&&c.push(e.jsxs("div",{children:[e.jsx("h3",{children:"IPsec VPN"}),e.jsx("ul",{className:"objlist",children:h.map((a,s)=>e.jsxs("li",{children:[a.name,": ",a.local_networks," ⇄ ",a.remote_endpoint," (",a.remote_networks,")"]},s))})]},"ipsec"))}if(i.kind.startsWith("net_")){const o=n.vms.filter(m=>(m.net_ids??[]).includes(t.net_id));o.length&&c.push(e.jsxs("div",{children:[e.jsx("h3",{children:k(o.length,"VM")}),e.jsxs("ul",{className:"objlist",children:[o.slice(0,40).map(m=>e.jsxs("li",{children:[m.name," · ",m.vapp," · ",m.primary_ip??"no IP"]},`${m.vapp}|${m.name}`)),o.length>40&&e.jsxs("li",{children:["+",o.length-40," more"]})]})]},"vms"))}if(i.kind==="vapp"){const o=n.vms.filter(m=>m.vdc===t.vdc&&m.vapp===t.name);c.push(e.jsxs("div",{children:[e.jsx("h3",{children:k(o.length,"VM")}),e.jsx("ul",{className:"objlist",children:o.map(m=>e.jsxs("li",{children:[m.name," · ",m.status," · ",m.vcpus," vCPU / ",se(m.memory_mib)]},m.name))})]},"vms"))}return i.kind==="vm"&&t.vc_cluster&&t.vc_source&&c.push(e.jsxs("p",{children:["In vCenter: ",e.jsx("b",{children:t.vc_vm})," on ",e.jsx(A,{to:`/p/${l}/clusters/${t.vc_source}/${encodeURIComponent(t.vc_cluster)}`,children:t.vc_cluster}),t.cluster_readiness?e.jsxs(e.Fragment,{children:[" · VCF 9.1 readiness ",e.jsx(V,{status:t.cluster_readiness})]}):null]},"vc")),i.kind==="transit_gateway"&&t.firewall&&(v.push(e.jsxs(T,{kind:String(t.firewall).startsWith("skipped")?"warn":"info",children:["Firewall migration: ",t.firewall]},"fw")),(t.reasons?.length||t.stateful?.length)&&c.push(e.jsxs("p",{children:[t.model==="centralized"?"Centralized because of: ":"",[...t.reasons??[],...t.stateful??[]].join(", ")]},"why"))),i.kind==="vpc"&&t.note&&v.push(e.jsx(T,{kind:"warn",children:t.note},"note")),e.jsx(ue,{title:i.label,sub:i.sub,onClose:p,children:e.jsxs("div",{className:"stack",style:{gap:14},children:[v,e.jsx(ye,{row:t,skip:["reasons","stateful","firewall","note"]}),c]})})}function ae({title:i,hint:n,graph:l,d:p,pid:t,legend:v,levels:c}){const o=we(l),[m,h]=f.useState(null);return e.jsxs(d,{title:i,hint:n,children:[e.jsxs("div",{className:"stack",style:{gap:10},children:[e.jsxs("div",{className:"tg-toolbar",children:[c.map(a=>e.jsxs("button",{className:"btn sm",onClick:()=>o.all(a.cols),children:[e.jsx(F,{name:"plus-circle"})," ",a.label]},a.label)),e.jsxs("button",{className:"btn sm",onClick:o.none,disabled:!o.expanded.size,children:[e.jsx(F,{name:"minus-circle"})," Collapse all"]}),e.jsx("span",{style:{flex:1}}),e.jsx("div",{className:"tg-legend",children:v.map(([a,s])=>e.jsxs("span",{children:[e.jsx("i",{className:a}),s]},a))})]}),e.jsx(he,{graph:l,expanded:o.expanded,onToggle:o.toggle,selected:m?.id,onSelect:h,icons:be,ariaLabel:i})]}),m&&e.jsx(je,{node:m,d:p,pid:t,onClose:()=>h(null)})]})}function fe({d:i,pid:n}){const l=i.vcfa,p=l.design,t=[{key:"vcd",label:"Cloud Director",render:o=>e.jsxs(e.Fragment,{children:[e.jsx("b",{children:o.vcd})," ",e.jsxs("span",{className:"muted",children:["· ",b(o.count)]})]})},{key:"examples",label:"In this organization",className:"w-sm",render:o=>e.jsx("div",{className:"list-cell",children:o.examples||"–"})},{key:"vcfa",label:"VCF Automation 9.1",render:o=>e.jsx("b",{children:o.vcfa})},{key:"target",label:"Becomes",className:"w-sm",render:o=>e.jsx("div",{className:"list-cell",children:o.target||"–"})},{key:"how",label:"How",value:o=>["tool","partial","verify","rebuild","none"].indexOf(o.how),csv:o=>o.how_label,render:o=>e.jsx(ve,{how:o.how,text:o.how_label})},{key:"note",label:"Note",className:"w-lg"},{key:"count",label:"Count",hidden:!0}],v=g(`
    name:Subnet:b
    from:Org VDC network
    cidr:CIDR:mono
    type:Subnet type
    vpc:VPC
    vms:VMs:int
    why:Why`,{type:{render:o=>o.how==="tool"?o.type:e.jsx(V,{status:ne[o.how],text:o.type})}}),c=l.regions.flatMap(o=>o.quotas.map(m=>({...m,region:o.name,pvdc:o.from})));return e.jsxs("div",{className:"stack",children:[e.jsx(T,{children:l.note}),e.jsx(d,{title:"Suggested design",hint:e.jsxs(e.Fragment,{children:["From the organization's edge gateways, uplinks and addressing",p.source?e.jsxs(e.Fragment,{children:[" · connectivity designs after the ",e.jsx("a",{href:p.source,target:"_blank",rel:"noopener",children:"VCF 9.1 CTGW external connectivity series"})]}):null]}),children:e.jsxs("dl",{className:"facts",children:[e.jsx("dt",{children:"Organization"}),e.jsxs("dd",{children:[e.jsx("b",{children:l.organization})," · ",l.org_type]}),e.jsx("dt",{children:"External connection"}),e.jsxs("dd",{children:[e.jsx("b",{children:p.provider_gateway==="dedicated"?"Dedicated":p.provider_gateway==="none"?"None":"Shared"})," — ",p.provider_text]}),e.jsx("dt",{children:"Transit gateway"}),e.jsxs("dd",{children:[e.jsx("b",{children:p.tgw==="centralized"?"Centralized":"Distributed"})," — ",p.tgw_text,p.tgw_reasons?.length?e.jsxs("div",{className:"sub",children:["Edge services in use: ",p.tgw_reasons.join(", ")]}):null]}),e.jsx("dt",{children:"Connectivity"}),e.jsxs("dd",{children:[e.jsx("b",{children:p.connectivity==="baseline"?"Default Outbound NAT":p.connectivity==="public"?"Public subnets":`Design ${p.connectivity}`})," — ",String(p.connectivity_text).replace(/^Design [A-D] - /,""),p.exits?.length?e.jsxs("div",{className:"sub",children:["Exits today: ",p.exits.join(", ")]}):null]})]})}),e.jsx(ae,{title:"VCF Automation tenant",graph:l.topology,d:i,pid:n,hint:"External connections → transit gateways (one per edge gateway) → VPCs (one per Org VDC or VDC group) → subnets → vSphere Namespaces (one per vApp). Click a box for details.",legend:[["k-tgw","transit gateway"],["k-vpc","VPC"],["k-subnet","subnet"],["k-ns","namespace"]],levels:[{label:"Show namespaces",cols:[4]}]}),e.jsx(d,{title:"Object mapping",hint:"Migration Tool: carried by the tool · Partial: closest construct · Verify: exists in 9.1, confirm in the migration guide · Rebuild: recreate in VCF Automation · No equivalent",flush:!0,children:e.jsx(u,{rows:l.mapping,cols:t,rowKey:o=>o.id,csv:`vcfa-mapping-${i.org.name}`})}),l.gaps.length>0&&e.jsx(d,{title:"Gaps and workarounds",flush:!0,children:e.jsx(u,{rows:l.gaps,rowKey:o=>o.id,csv:`vcfa-gaps-${i.org.name}`,cols:g(`
            title:Gap:b
            count:Count:int
            impact:Impact
            workaround:Workaround`,{impact:{className:""},workaround:{className:""}})})}),e.jsx(d,{title:"Regions and region quotas",hint:"Each Provider VDC becomes a region; each Org VDC becomes the organization's quota in it",flush:!0,children:e.jsx(u,{rows:c,rowKey:o=>`${o.region}|${o.from}`,csv:`vcfa-region-quotas-${i.org.name}`,cols:g(`
          region:Region:b
          from:From Org VDC
          allocation_model:Allocation model
          cpu_limit_ghz:CPU limit GHz:num
          cpu_reserved_ghz:CPU reserved GHz:num
          mem_limit_gib:Memory limit GiB:int
          mem_reserved_gib:Memory reserved GiB:int
          storage_limit_gib:Storage limit GiB:int
          used_vcpu_on:vCPU on today:int
          namespaces:Namespaces:int
          storage_classes:Storage classes:list
          vm_classes:VM classes:list
          note:Note`,{note:{className:""}})})}),e.jsx(d,{title:"Transit gateways",flush:!0,children:e.jsx(u,{rows:l.transit_gateways,rowKey:o=>o.name,csv:`vcfa-transit-gateways-${i.org.name}`,cols:g(`
          name:Transit gateway:b
          from:From edge gateway
          model:Model
          connections:External connections:list
          services:Services:list
          firewall:Firewall migration`,{firewall:{className:"",render:o=>String(o.firewall).startsWith("skipped")?e.jsx(V,{status:"remediate",text:o.firewall}):o.firewall}})})}),e.jsx(d,{title:"VPC subnets",flush:!0,children:e.jsx(u,{rows:l.subnets,rowKey:o=>o.name,csv:`vcfa-subnets-${i.org.name}`,cols:v,search:!0})}),e.jsx(d,{title:"vSphere Namespaces",hint:"One per vApp; names follow <Org VDC>-<vApp> as DNS labels",flush:!0,children:e.jsx(u,{rows:l.namespaces,rowKey:o=>o.name,csv:`vcfa-namespaces-${i.org.name}`,search:!0,cols:g(`
          name:Namespace:b
          vapp:From vApp
          region_quota:Region quota (Org VDC)
          vms:VMs:int
          vcpu:vCPU:int
          memory_gib:Memory GiB:int
          subnets:Subnets:list
          vm_classes:VM classes:list
          -storage_classes:Storage classes:list`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"IP blocks",flush:!0,children:e.jsx(u,{rows:l.ip_blocks,rowKey:o=>o.name,csv:`vcfa-ip-blocks-${i.org.name}`,cols:g(`
            name:IP block:b
            kind:Kind
            from:From IP Space
            cidrs:CIDRs:mono
            quota:Default quota:int`),empty:"No IP Spaces."})}),e.jsx(d,{title:"Content libraries",flush:!0,children:e.jsx(u,{rows:l.content_libraries,rowKey:o=>o.name,csv:`vcfa-content-libraries-${i.org.name}`,cols:g(`
            name:Content library:b
            from:From catalog
            templates:Templates:int
            media:Media:int`),empty:"No catalogs."})})]}),e.jsxs(d,{title:"Security and identity",children:[e.jsxs("dl",{className:"facts",children:[e.jsx("dt",{children:"Network security groups"}),e.jsx("dd",{children:l.security.network_security_groups?.join(", ")||"–"}),l.security.other_groups?.length?e.jsxs(e.Fragment,{children:[e.jsx("dt",{children:"Static / dynamic groups"}),e.jsxs("dd",{children:[l.security.other_groups.join(", ")," ",e.jsx("span",{className:"muted",children:"(not listed as supported by the firewall migration)"})]})]}):null,e.jsx("dt",{children:"Transit gateway firewall"}),e.jsxs("dd",{children:[b(l.security.tgw_firewall_rules)," user rules",l.security.edges_firewall_skipped?.length?`, migration skipped for ${l.security.edges_firewall_skipped.join(", ")}`:""]}),e.jsx("dt",{children:"Distributed firewall"}),e.jsx("dd",{children:l.security.dfw_rules?`${b(l.security.dfw_rules)} rules to recreate as vDefend policies`:"–"}),e.jsx("dt",{children:"Identity providers"}),e.jsx("dd",{children:l.identity.providers?.map(o=>o==="INTEGRATED"?"local":o).join(", ")||"–"}),l.identity.local_users?.length?e.jsxs(e.Fragment,{children:[e.jsx("dt",{children:"Local users"}),e.jsx("dd",{children:l.identity.local_users.join(", ")})]}):null,e.jsx("dt",{children:"Groups"}),e.jsx("dd",{children:l.identity.groups?.join(", ")||"–"})]}),e.jsx("div",{className:"row",style:{marginTop:12,gap:14,flexWrap:"wrap"},children:Object.entries(l.sources).filter(([,o])=>o).map(([o,m])=>e.jsxs("a",{href:m,target:"_blank",rel:"noopener",children:[o.replace(/_/g," ")," ",e.jsx(F,{name:"external",size:12})]},o))})]})]})}function ke(){const i=X(),{sourceId:n,name:l}=ce(),p=`cloud-director/org?source=${n}&name=${encodeURIComponent(l??"")}`,{data:t,error:v}=Y(p),[c,o]=f.useState("topology"),[m,h]=f.useState("edges"),a=f.useMemo(()=>g(`
    name:VM:b
    vdc:Org VDC
    vapp:vApp
    status:Status
    vcpus:vCPU:int
    memory_mib:Memory:mib
    disk_mib:Disk:mib
    primary_ip:IP:mono
    network:Network
    vc_cluster:Cluster (vCenter)
    cluster_readiness:VCF 9.1 readiness
    -guest_os:Guest OS
    -sizing_policy:Sizing policy
    -storage_policy:Storage policy
    -placement_policy:Placement policy
    -compliant:Policy compliant:bool
    -hw_version:HW version:int
    -host:Host
    -vc_name:Name in vCenter
    -moref:MoRef
    -vc_match:vCenter match
    -created:Created:date`,{cluster_readiness:{render:r=>r.cluster_readiness?e.jsx(V,{status:r.cluster_readiness}):e.jsx("span",{className:"muted",children:r.vc_match==="matched"?"–":r.vc_match})},vc_cluster:{render:r=>r.vc_cluster?e.jsx(A,{to:`/p/${i}/clusters/${r.vc_source}/${encodeURIComponent(r.vc_cluster)}`,children:r.vc_cluster}):e.jsx("span",{className:"muted",children:"–"})}}),[i]);if(v)return e.jsxs("div",{className:"page",children:[e.jsx(de,{error:v}),e.jsx("p",{children:e.jsx(A,{to:`/p/${i}/cloud-director`,children:"Back to Cloud Director"})})]});if(!t)return e.jsx(Z,{what:l??"Organization"});const s=t.org,x=t.vcfa,S=[{key:"topology",label:"Tenant topology"},{key:"vcfa",label:"VCF Automation",count:x.gaps.length||void 0},{key:"vdcs",label:"Org VDCs",count:t.vdcs.length},{key:"networks",label:"Networks",count:t.networks.length},{key:"services",label:"Edge services",count:t.edges.length},{key:"workloads",label:"vApps & VMs",count:t.vms.length},{key:"catalogs",label:"Catalogs",count:t.catalogs.length},{key:"identity",label:"Identity",count:t.users.length},{key:"checks",label:"Migration checks",count:t.checks.length}],K={edges:[t.edges,`name:Edge gateway:b
owner:Owner
owner_type:Owner type
uplink_list:Uplinks:list
primary_ip:Primary IP:mono
edge_cluster:Edge cluster
snat_rules:SNAT:int
dnat_rules:DNAT:int
fw_user_rules:Firewall rules:int
ipsec_tunnels:IPsec:int
virtual_services:LB services:int
static_routes:Static routes:int
bgp:BGP:bool
-local_as:Local AS
-dns_forwarder:DNS forwarder:bool
-gateway_cidr:Gateway CIDR:mono`],nat:[t.nat,`edge:Edge gateway:b
name:Rule
type:Type
external_addresses:External:mono
external_port:Port
internal_addresses:Internal:mono
internal_port:Internal port
application:Application
applied_to:Applied to
-priority:Priority:int
-enabled:Enabled:bool`],firewall:[t.firewall,`edge:Edge gateway:b
category:Category
ord:Order:int
name:Rule
action:Action
direction:Direction
ip_protocol:IP
sources:Sources
destinations:Destinations
applications:Applications
-enabled:Enabled:bool
-logging:Logging:bool`],dfw:[t.dfw,`vdc_group:VDC group:b
ord:Order:int
name:Rule
action:Action
sources:Sources
destinations:Destinations
applications:Applications
context_profiles:Context profiles
-ip_protocol:IP`],groups:[[...t.firewall_groups,...t.app_ports.map(r=>({...r,type:`Port profile (${String(r.scope).toLowerCase()})`,ip_addresses:r.ports}))],`name:Name:b
type:Type
owner:Owner
edge:Edge gateway
ip_addresses:Addresses / ports:mono
members:Members`],ipsec:[t.ipsec,`edge:Edge gateway:b
name:Tunnel
local_endpoint:Local endpoint:mono
local_networks:Local networks:mono
remote_endpoint:Remote endpoint:mono
remote_networks:Remote networks:mono
authentication:Authentication
security_profile:Security profile`],routes:[t.routes,`edge:Edge gateway:b
name:Route
network:Network:mono
next_hops:Next hops:mono
system_owned:System:bool`],lb:[[...t.lb_services.map(r=>({...r,kind:"Virtual service"})),...t.lb_pools.map(r=>({...r,kind:"Pool",vip:`${r.members} members (${r.up_members} up)`}))],`edge:Edge gateway:b
kind:Kind
name:Name
vip:Virtual IP / members:mono
ports:Ports
pool:Pool
se_group:Service engine group
health:Health`]};return e.jsxs("div",{className:"page",children:[e.jsx(L,{title:e.jsxs(e.Fragment,{children:[s.name," ",s.display_name&&s.display_name!==s.name?e.jsxs("span",{className:"muted",style:{fontWeight:400},children:["· ",s.display_name]}):null]}),sub:e.jsxs(e.Fragment,{children:[e.jsx(A,{to:`/p/${i}/cloud-director`,children:"Cloud Director"})," › organization · VCF Automation migration ",e.jsx(oe,{v:t.verdict})]})}),e.jsxs("div",{className:"stack",children:[e.jsxs("div",{className:"grid gauto",children:[e.jsx(N,{label:"Org VDCs",value:b(s.vdcs),foot:`${(s.pvdcs??[]).join(", ")}${s.vdc_groups?` · ${k(s.vdc_groups,"VDC group")}`:""}`}),e.jsx(N,{label:"Workloads",value:b(s.vms),unit:"VMs",foot:`${b(s.vms_on)} on · ${k(s.vapps,"vApp")} · ${b(s.vcpu_on)} vCPU on`}),e.jsx(N,{label:"Networks",value:b(s.networks),foot:`${b(s.routed_nets)} routed · ${b(s.isolated_nets)} isolated · ${b(s.imported_nets)} imported`}),e.jsx(N,{label:"Edge gateways",value:b(s.edges),foot:`${b(s.nat_rules)} NAT · ${b(s.fw_rules)} firewall · ${b(s.ipsec_tunnels)} IPsec · ${b(s.lb_services)} LB`}),e.jsx(N,{label:"VCF Automation",value:`${b(x.namespaces.length)} namespaces`,foot:`${k(x.vpcs.length,"VPC")} · ${k(x.transit_gateways.length,"transit gateway")} · ${k(x.gaps.length,"gap")}`})]}),t.checks.filter(r=>r.readiness==="blocker").length>0&&e.jsx(T,{kind:"crit",children:t.checks.filter(r=>r.readiness==="blocker").map(r=>r.detail).join(" ")}),e.jsx(Q,{value:c,onChange:o,tabs:S}),c==="topology"&&e.jsx(ae,{title:"Tenant topology",graph:t.topology,d:t,pid:i,hint:"Provider gateways → edge gateways → Org VDCs and VDC groups → networks → vApps → VMs. Expand a network for its vApps and a vApp for its VMs; click a box for details.",legend:[["k-pgw","provider gateway"],["k-edge","edge gateway"],["k-vdc","Org VDC / VDC group"],["k-routed","routed"],["k-iso","isolated"],["k-imp","imported"],["k-vapp","vApp"]],levels:[{label:"Show vApps",cols:[4]},{label:"Show VMs",cols:[4,5]}]}),c==="vcfa"&&e.jsx(fe,{d:t,pid:i}),c==="vdcs"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"Org VDCs",hint:"Each becomes a region quota in VCF Automation",flush:!0,children:e.jsx(u,{rows:t.vdcs,rowKey:r=>r.name,csv:`org-vdcs-${s.name}`,cols:g(`
                name:Org VDC:b
                allocation_model:Allocation model
                pvdc:Provider VDC
                enabled:Enabled:bool
                vdc_group:VDC group
                cpu_limit_mhz:CPU limit:mhz
                cpu_used_mhz:CPU used:mhz
                mem_limit_mib:Memory limit:mib
                mem_used_mib:Memory used:mib
                storage_limit_mib:Storage limit:mib
                storage_used_mib:Storage used:mib
                vm_count:VMs:int
                vapp_count:vApps:int
                edges:Edge gateways:list
                -fast_provisioning:Fast provisioning:bool
                -cpu_guaranteed_pct:CPU guaranteed:pct
                -mem_guaranteed_pct:Memory guaranteed:pct
                -network_pool:Network pool
                -default_vm_policy:Default VM policy
                -clusters:vCenter clusters:list`)})}),t.vdc_groups.length>0&&e.jsx(d,{title:"VDC groups",flush:!0,children:e.jsx(u,{rows:t.vdc_groups,rowKey:r=>r.name,csv:`vdc-groups-${s.name}`,cols:g(`
                  name:VDC group:b
                  type:Type
                  vdcs:Org VDCs
                  dfw:Distributed firewall:bool
                  local_egress:Local egress:bool
                  status:Status`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"Storage policies",hint:"Become storage classes",flush:!0,children:e.jsx(u,{rows:t.storage_policies,rowKey:r=>`${r.vdc}|${r.name}`,csv:`vdc-storage-policies-${s.name}`,cols:g(`
                  vdc:Org VDC:b
                  name:Policy
                  is_default:Default:bool
                  used_mib:Used:mib
                  limit_mib:Limit:mib
                  used_pct:Used %:pct`)})}),e.jsx(d,{title:"VM policies",hint:"Sizing policies become VM classes",flush:!0,children:e.jsx(u,{rows:t.vm_policies,rowKey:r=>`${r.vdc}|${r.policy}`,csv:`vdc-vm-policies-${s.name}`,cols:g(`
                  vdc:Org VDC:b
                  policy:Policy
                  sizing_only:Sizing:bool
                  is_default:Default:bool`)})})]})]}),c==="networks"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"Org VDC networks",flush:!0,children:e.jsx(u,{rows:t.networks,rowKey:r=>String(r.net_id),csv:`org-vdc-networks-${s.name}`,search:!0,cols:g(`
                name:Network:b
                kind:Kind
                owner:Owner
                connected_to:Edge gateway
                gateway_cidr:Gateway CIDR:mono
                ip_ranges:IP ranges:mono
                used_ips:Used IPs:int
                vms:VMs:int
                vapps:vApps:int
                shared:Shared:bool
                -dns:DNS:mono
                -backing_type:Backing type
                -backing:Backing
                -status:Status`,{kind:{render:r=>r.kind==="routed"?"routed":e.jsx(V,{status:r.kind==="isolated"?"na":"review",text:r.kind})}})})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"Provider gateways",flush:!0,children:e.jsx(u,{rows:t.provider_gateways,rowKey:r=>r.name,csv:`provider-gateways-${s.name}`,cols:g(`
                  name:Provider gateway:b
                  backing_kind:Backing
                  gateway_cidr:Gateway CIDR:mono
                  dedicated:Dedicated:bool`)})}),e.jsx(d,{title:"IP Spaces",hint:"Private ones are this organization's; public and shared spaces are the provider's",flush:!0,children:e.jsx(u,{rows:t.ip_spaces,rowKey:r=>r.name,csv:`ip-spaces-${s.name}`,cols:g(`
                  name:IP Space:b
                  type:Type
                  internal_scopes:Internal scopes:mono
                  route_adv:Advertised:bool`)})})]})]}),c==="services"&&e.jsx(d,{title:"Edge services",actions:e.jsx(me,{value:m,onChange:h,label:"Service",options:[{key:"edges",label:"Edge gateways"},{key:"nat",label:`NAT (${t.nat.length})`},{key:"firewall",label:`Firewall (${t.firewall.length})`},{key:"dfw",label:`Distributed FW (${t.dfw.length})`},{key:"groups",label:"Groups & profiles"},{key:"ipsec",label:`IPsec (${t.ipsec.length})`},{key:"routes",label:`Routes (${t.routes.length})`},{key:"lb",label:`Load balancer (${t.lb_services.length})`}]}),flush:!0,children:e.jsx(u,{rows:K[m][0],rowKey:(r,y)=>`${m}|${y}`,csv:`${m}-${s.name}`,search:!0,cols:g(K[m][1])},m)}),c==="workloads"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"vApps",hint:"Each becomes a vSphere Namespace",flush:!0,children:e.jsx(u,{rows:t.vapps,rowKey:r=>`${r.vdc}|${r.name}`,csv:`vapps-${s.name}`,search:!0,cols:g(`
                name:vApp:b
                vdc:Org VDC
                status:Status
                vms:VMs:int
                vcpus:vCPU:int
                memory_mib:Memory:mib
                storage_mib:Storage:mib
                owner:Owner
                expired:Lease expired:bool
                -created:Created:date`)})}),e.jsx(d,{title:"VMs",hint:"With the vCenter cluster VEAT matched (MoRef, else the name in vCenter) and that cluster's VCF 9.1 readiness",flush:!0,children:e.jsx(u,{rows:t.vms,rowKey:r=>`${r.vdc}|${r.vapp}|${r.name}`,csv:`vms-${s.name}`,search:!0,cols:a,maxHeight:640})})]}),c==="catalogs"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"Catalogs",hint:"Become content libraries; vApp templates become OVA items",flush:!0,children:e.jsx(u,{rows:t.catalogs,rowKey:r=>r.name,csv:`catalogs-${s.name}`,cols:g(`
                name:Catalog:b
                owner:Owner
                templates:Templates:int
                media:Media:int
                published:Published:bool
                shared:Shared:bool`)})}),e.jsx(d,{title:"vApp templates and media",flush:!0,children:e.jsx(u,{rows:[...t.templates.map(r=>({...r,kind:"vApp template"})),...t.media.map(r=>({...r,kind:`Media (${r.media_type??"?"})`}))],rowKey:(r,y)=>`${r.kind}|${r.name}|${y}`,csv:`catalog-items-${s.name}`,cols:g(`
                name:Item:b
                kind:Kind
                catalog:Catalog
                storage_policy:Storage policy
                gold_master:Gold master:bool
                size_mib:Size:mib
                created:Created:date`)})}),t.named_disks.length>0&&e.jsx(d,{title:"Named disks",flush:!0,children:e.jsx(u,{rows:t.named_disks,rowKey:r=>r.name,csv:`named-disks-${s.name}`,cols:g(`
                  name:Named disk:b
                  vdc:Org VDC
                  size_mib:Size:mib
                  storage_policy:Storage policy
                  attached_vms:Attached VMs:int
                  shareable:Shareable:bool`)})})]}),c==="identity"&&e.jsxs(e.Fragment,{children:[e.jsx(d,{title:"Users",hint:"E-mail addresses and passwords are never collected",flush:!0,children:e.jsx(u,{rows:t.users,rowKey:r=>r.username,csv:`users-${s.name}`,search:!0,cols:g(`
                username:User:b
                full_name:Name
                provider_type:Provider
                roles:Roles
                role_from_group:Role from group:bool
                enabled:Enabled:bool
                locked:Locked:bool`,{provider_type:{render:r=>r.provider_type==="INTEGRATED"?"local":r.provider_type}})})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(d,{title:"Groups",flush:!0,children:e.jsx(u,{rows:t.groups,rowKey:r=>r.name,csv:`groups-${s.name}`,cols:g(`name:Group:b
role:Role
provider_type:Provider`),empty:"No groups."})}),e.jsx(d,{title:"Roles",flush:!0,children:e.jsx(u,{rows:t.roles,rowKey:r=>r.name,csv:`roles-${s.name}`,cols:g(`name:Role:b
read_only:Read only:bool
description:Description`)})})]}),e.jsx(d,{title:"Organization settings",flush:!0,children:e.jsx(u,{rows:t.settings,rowKey:(r,y)=>String(y),csv:`org-settings-${s.name}`,cols:g(`area:Area
setting:Setting:mono
value:Value`)})})]}),c==="checks"&&e.jsx(d,{title:"VCF Automation migration checks",hint:"This organization's findings plus the provider-wide ones",flush:!0,children:e.jsx(ie,{rows:t.checks,csv:`vcfa-checks-${s.name}`})}),t.health.length>0&&c==="checks"&&e.jsx(d,{title:"Health reported by the collector",flush:!0,children:e.jsx(u,{rows:t.health,rowKey:(r,y)=>String(y),csv:`health-${s.name}`,cols:g(`name:Object:b
kind:Kind
message:Message`)})})]})]})}function Ve(){return e.jsx(q,{children:e.jsx(ke,{})})}export{ie as CheckTable,Ve as CloudOrg,Ne as default};

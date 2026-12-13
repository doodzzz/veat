import{j as e,N as D,D as n,u as P,b as S,l as C,P as V,Z as K,c as j,L as A,f as R,T as x,y as _,i as u,B as k,v as I,C as i,e as w,I as $,K as U,E as G,x as B,J as L,G as H,_ as W}from"./index-53BuXiKv.js";import{M as q}from"./charts-dYfq1i1J.js";import{c,u as X,T as J,F as Z}from"./rowkit-DnKd_moa.js";const M={blocked:"Blocked",remediate:"Remediate first",review:"Review",ready:"Ready"},z=({v:l})=>e.jsx(w,{status:l,text:M[l]??l}),O={tool:"ready",partial:"review",verify:"low",rebuild:"remediate",none:"blocked"},Q=({how:l,text:a})=>e.jsx(w,{status:O[l]??"na",text:a}),Y={provider_gateway:"network-globe",edge:"router",vdc_group:"layers",vdc:"data-cluster",net_routed:"network-switch",net_isolated:"lock",net_imported:"connect",net_direct:"connect",vapp:"applications",vm:"vm",external_connection:"network-globe",transit_gateway:"router",vpc:"cloud-network",subnet:"network-switch",namespace:"namespace"};function F({rows:l,csv:a,showOrg:m}){const g=[{key:"readiness",label:"Impact",value:t=>({blocker:0,remediate:1,review:2})[t.readiness]??3,csv:t=>t.readiness,render:t=>e.jsx(w,{status:t.readiness})},{key:"title",label:"Check",className:"",render:t=>e.jsx("b",{children:t.title})},...m?[{key:"org",label:"Organization",render:t=>t.org??e.jsx("span",{className:"muted",children:"provider-wide"})}]:[],{key:"object",label:"Object",render:t=>e.jsxs(e.Fragment,{children:[t.object," ",e.jsxs("span",{className:"muted",children:["· ",String(t.object_type).replace(/^vcd_/,"").replace(/_/g," ")]})]})},{key:"detail",label:"Detail",className:""},{key:"recommendation",label:"What to do",className:"",hidden:!0},{key:"reference",label:"Reference",render:t=>t.reference?e.jsxs("a",{href:t.reference,target:"_blank",rel:"noopener",children:["Source ",e.jsx($,{name:"external",size:12})]}):"–",csv:t=>t.reference},{key:"rule_id",label:"Rule",hidden:!0}];return e.jsx(n,{rows:l,cols:g,rowKey:(t,v)=>`${t.rule_id}|${t.object}|${v}`,csv:a,search:!0,empty:"No migration check applies.",initialSort:{key:"readiness",dir:"asc"}})}function ee(){const l=P(),{data:a,error:m}=S("cloud-director"),[g,t]=C.useState("orgs");if(m)return e.jsxs("div",{className:"page",style:{maxWidth:900},children:[e.jsx(V,{title:"VMware Cloud Director"}),e.jsxs(K,{title:"No Cloud Director export in this project",children:["Collect the Cloud Director with VEAT Collector 1.8 or later (",e.jsx("span",{className:"mono",children:"collect --source vcd"}),", or Source › Cloud Director on its web page) and import the ",e.jsx("span",{className:"mono",children:"VEAT-Collector_vcd_export_…xlsx"})," workbook under"," ",e.jsx(j,{to:`/p/${l}/sources`,children:"Data sources"}),", together with the exports of the vCenters it manages."]})]});if(!a)return e.jsx(A,{what:"Cloud Director"});const v=a.totals,h=a.sites[0]??{},r=a.orgs.reduce((s,b)=>({...s,[b.verdict]:(s[b.verdict]??0)+1}),{}),p=s=>`/p/${l}/cloud-director/org/${s.source_id}/${encodeURIComponent(s.name)}`,y=[{key:"name",label:"Organization",render:s=>e.jsx(j,{to:p(s),children:e.jsx("b",{children:s.name})})},{key:"display_name",label:"Display name"},{key:"vdcs",label:"Org VDCs",num:!0},{key:"vapps",label:"vApps",num:!0},{key:"vms",label:"VMs",num:!0,render:s=>e.jsxs(e.Fragment,{children:[u(s.vms)," ",e.jsxs("span",{className:"muted",children:["· ",u(s.vms_on)," on"]})]})},{key:"edges",label:"Edge gateways",num:!0},{key:"networks",label:"Networks",value:s=>s.networks,render:s=>e.jsxs(e.Fragment,{children:[u(s.networks),s.isolated_nets||s.imported_nets?e.jsxs("span",{className:"muted",children:[" · ",[s.isolated_nets?`${s.isolated_nets} isolated`:"",s.imported_nets?`${s.imported_nets} imported`:""].filter(Boolean).join(", ")]}):null]})},{key:"idps",label:"Identity",render:s=>(s.idps??[]).map(b=>b==="INTEGRATED"?"local":b.toLowerCase()).join(", ")||"–",csv:s=>(s.idps??[]).join("; ")},{key:"verdict",label:"VCF Automation migration",value:s=>["blocked","remediate","review","ready"].indexOf(s.verdict),csv:s=>s.verdict,render:s=>e.jsxs(e.Fragment,{children:[e.jsx(z,{v:s.verdict})," ",e.jsx("span",{className:"muted",children:[s.blockers&&`${s.blockers} blocker`,s.remediations&&`${s.remediations} remediate`,s.reviews&&`${s.reviews} review`].filter(Boolean).join(" · ")})]})},{key:"vcpu_on",label:"vCPU on",hidden:!0},{key:"mem_on_mib",label:"Memory on MiB",hidden:!0},{key:"pvdcs",label:"Provider VDCs",hidden:!0,csv:s=>(s.pvdcs??[]).join("; ")}],d=[{key:"orgs",label:"Organizations",count:a.orgs.length},{key:"provider",label:"Compute & storage",count:a.pvdcs.length},{key:"networking",label:"Networking",count:a.provider_gateways.length},{key:"policies",label:"Policies & roles",count:a.compute_policies.length},{key:"platform",label:"Cells, certificates & plug-ins",count:a.cells.length},{key:"migration",label:"Migration to VCF Automation",count:a.org_checks.length},{key:"health",label:"Health",count:a.health.length}];return e.jsxs("div",{className:"page",children:[e.jsx(V,{title:"VMware Cloud Director",sub:e.jsxs(e.Fragment,{children:["From the VEAT Collector Cloud Director export",a.sites.length>1?"s":"",": ",a.sites.map(s=>`${s.site??s.server} (Cloud Director ${s.version}, collected ${R(s.exported_at)})`).join("; "),". Select an organization for its tenant topology and its VCF Automation counterpart."]})}),e.jsxs("div",{className:"stack",children:[e.jsxs("div",{className:"grid gauto",children:[e.jsx(x,{label:"Cloud Director",value:h.version??"–",foot:`${_(a.cells.length,"cell")} · API ${h.api_version??"?"}`}),e.jsx(x,{label:"Organizations",value:u(v.orgs),foot:`${_(v.vdcs,"Org VDC")} on ${_(v.pvdcs,"Provider VDC")}`}),e.jsx(x,{label:"VMs",value:u(v.vms),foot:`${u(v.vms_on)} powered on · ${u(v.vapps)} vApps · ${u(v.vms_matched)} matched in vCenter exports`}),e.jsx(x,{label:"Networking",value:u(v.edges),unit:"edge gateways",foot:`${_(v.networks,"Org VDC network")} · ${_(v.provider_gateways,"provider gateway")}`}),e.jsx(x,{label:"VCF Automation migration",value:r.blocked?`${u(r.blocked)} blocked`:r.remediate?`${u(r.remediate)} to remediate`:"No blocker",foot:`${_(a.orgs.length,"organization")}: ${Object.entries(r).map(([s,b])=>`${b} ${M[s]?.toLowerCase()??s}`).join(", ")}`})]}),a.checks.some(s=>s.readiness==="blocker")&&e.jsxs(k,{kind:"crit",children:[a.checks.filter(s=>s.readiness==="blocker").map(s=>s.detail).join(" ")," ",e.jsx("button",{className:"link",onClick:()=>t("migration"),children:"Migration to VCF Automation"})]}),e.jsx(I,{value:g,onChange:t,tabs:d}),g==="orgs"&&e.jsx(i,{title:"Organizations",hint:"Open an organization for its tenant topology, objects and VCF Automation counterpart",flush:!0,children:e.jsx(n,{rows:a.orgs,cols:y,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-organizations",search:!0})}),g==="provider"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"vCenters",hint:"Registered in Cloud Director; 'Imported as' is the vCenter export VEAT matched it to (by URL, name or instance UUID)",flush:!0,children:e.jsx(n,{rows:a.vcenters,csv:"cloud-director-vcenters",rowKey:s=>`${s.source_id}|${s.name}`,cols:c(`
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
                -nsxv_manager:NSX-V Manager`,{imported_as:{render:s=>s.imported_as?s.imported_as:e.jsx("span",{className:"muted",children:"not imported"})}})})}),e.jsx(i,{title:"Provider VDCs",hint:"Each becomes a region in VCF Automation",flush:!0,children:e.jsx(n,{rows:a.pvdcs,csv:"cloud-director-provider-vdcs",rowKey:s=>`${s.source_id}|${s.name}`,cols:c(`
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
                -gpu:GPU:bool`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"NSX Managers",flush:!0,children:e.jsx(n,{rows:a.nsx,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-nsx-managers",cols:c(`
                  name:NSX Manager:b
                  deployment_type:Type
                  url:URL:mono`)})}),e.jsx(i,{title:"Provider VDC storage policies",flush:!0,children:e.jsx(n,{rows:a.pvdc_storage,rowKey:s=>`${s.source_id}|${s.pvdc}|${s.name}`,csv:"cloud-director-pvdc-storage-policies",cols:c(`
                  name:Storage policy:b
                  pvdc:Provider VDC
                  used_mib:Used:mib
                  total_mib:Total:mib
                  -allocated_mib:Allocated:mib
                  -iops_limiting:IOPS limiting:bool`)})})]}),e.jsx(i,{title:"Datastores",flush:!0,children:e.jsx(n,{rows:a.datastores,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-datastores",search:!0,cols:c(`
                name:Datastore:b
                vcenter:vCenter
                type:Type
                capacity_mib:Capacity:mib
                used_mib:Used:mib
                free_pct:Free:pct
                provisioned_mib:Provisioned:mib
                pvdcs:Provider VDCs:int`,{free_pct:{render:s=>e.jsx(q,{value:100-(s.free_pct??0),warn:85,crit:90,text:`${W(s.free_pct,"pct")} free`})}})})}),e.jsx(i,{title:"Hosts",flush:!0,children:e.jsx(n,{rows:a.hosts,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-hosts",search:!0,cols:c(`
                name:Host:b
                vcenter:vCenter
                version:ESX
                connection_state:Connection
                maintenance:Maintenance:bool
                vms:VMs:int
                -hung:Hung:bool`)})})]}),g==="networking"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"Provider gateways",hint:"External networks backed by a Tier-0 or VRF; each becomes an external connection in VCF Automation",flush:!0,children:e.jsx(n,{rows:a.provider_gateways,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-provider-gateways",cols:c(`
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
                -total_ips:Total IPs:int`)})}),e.jsx(i,{title:"IP Spaces",hint:"Public and shared-services spaces become external IP blocks; private spaces become private VPC or TGW blocks",flush:!0,children:e.jsx(n,{rows:a.ip_spaces,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-ip-spaces",cols:c(`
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
                -prefixes:Prefixes:mono`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"Edge clusters",flush:!0,children:e.jsx(n,{rows:a.edge_clusters,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-edge-clusters",cols:c(`
                  name:Edge cluster:b
                  nodes:Nodes:int
                  edges:Edge gateways:int
                  avg_cpu_pct:CPU:pct
                  avg_mem_pct:Memory:pct
                  -nsx_manager:NSX Manager`)})}),e.jsx(i,{title:"Network pools",flush:!0,children:e.jsx(n,{rows:a.network_pools,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-network-pools",cols:c(`
                  name:Network pool:b
                  type:Type
                  transport_zone:Transport zone
                  network_provider:NSX Manager`)})})]})]}),g==="policies"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"VM policies",hint:"Sizing policies become VM classes; placement policies map to zones",flush:!0,children:e.jsx(n,{rows:a.compute_policies,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-vm-policies",search:!0,cols:c(`
                name:Policy:b
                type:Type
                sizing_only:Sizing only:bool
                vcpus:vCPU:int
                memory_mib:Memory:mib
                cpu_reservation:CPU reservation:num
                mem_reservation:Memory reservation:num
                vgpu_profiles:vGPU profiles
                pvdc_policy:Provider VDC policy
                vdcs:Org VDCs:int`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"Global roles",flush:!0,children:e.jsx(n,{rows:a.global_roles,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-global-roles",cols:c(`
                  name:Role:b
                  tenants:Published to
                  -bundle_key:Bundle key`)})}),e.jsx(i,{title:"Rights bundles",flush:!0,children:e.jsx(n,{rows:a.rights_bundles,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-rights-bundles",cols:c(`
                  name:Rights bundle:b
                  tenants:Published to
                  -description:Description`)})})]})]}),g==="platform"&&e.jsxs(e.Fragment,{children:[e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"Cells",flush:!0,children:e.jsx(n,{rows:a.cells,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-cells",cols:c(`
                  name:Cell:b
                  primary_ip:Primary IP:mono
                  active:Active:bool
                  version:Version`)})}),e.jsx(i,{title:"UI plug-ins",flush:!0,children:e.jsx(n,{rows:a.plugins,rowKey:s=>`${s.source_id}|${s.name}`,csv:"cloud-director-plugins",cols:c(`
                  name:Plug-in:b
                  vendor:Vendor
                  version:Version
                  enabled:Enabled:bool
                  tenant_scoped:Tenants:bool`)})})]}),e.jsx(i,{title:"Certificates",hint:"Days left when the export was collected",flush:!0,children:e.jsx(n,{rows:a.certificates,rowKey:s=>`${s.source_id}|${s.alias}`,csv:"cloud-director-certificates",cols:c(`
                alias:Alias:b
                subject:Subject
                issuer:Issuer
                valid_until:Valid until:date
                days_left:Days left:int`,{days_left:{render:s=>s.days_left<0?e.jsx(w,{status:"blocked",text:`expired ${-s.days_left} d ago`}):s.days_left<=30?e.jsx(w,{status:"remediate",text:`${s.days_left} d`}):u(s.days_left)}})})}),e.jsx(i,{title:"Provider settings",hint:"General, LDAP and e-mail settings as Cloud Director returns them (secrets are never collected)",flush:!0,children:e.jsx(n,{rows:a.settings,rowKey:(s,b)=>`${s.source_id}|${b}`,csv:"cloud-director-settings",search:!0,maxHeight:420,cols:c(`
                area:Area
                setting:Setting:mono
                value:Value`)})})]}),g==="migration"&&e.jsxs(e.Fragment,{children:[e.jsx(k,{children:"VCF Automation 9.1 migrates Cloud Director in place with its Migration Tool: provider infrastructure, then each organization's infrastructure, then its workloads. Each organization becomes an All Apps organization. Its Org VDCs become region quotas, its vApps become vSphere Namespaces and its edge gateways become transit gateways. Run the Environment Assessment Tool and request Broadcom's migration guide before planning cut-overs."}),e.jsx(i,{title:"Organizations",hint:"The worst finding decides: provider-wide blockers apply to every organization",flush:!0,children:e.jsx(n,{rows:a.orgs,rowKey:s=>`${s.source_id}|${s.name}`,csv:"vcfa-migration-organizations",cols:[y[0],y[8],{key:"vms",label:"VMs",num:!0},{key:"vapps",label:"vApps → namespaces",num:!0},{key:"edges",label:"Edge gateways → transit gateways",num:!0}]})}),e.jsx(i,{title:"Migration checks",hint:e.jsxs(e.Fragment,{children:["Every finding of the VCF Automation migration checks, also listed under ",e.jsx(j,{to:`/p/${l}/readiness`,children:"VCF 9.1 readiness"})]}),flush:!0,children:e.jsx(F,{rows:a.org_checks,csv:"vcfa-migration-checks",showOrg:!0})})]}),g==="health"&&e.jsx(i,{title:"Health reported by the collector",hint:e.jsxs(e.Fragment,{children:["VEAT's own Cloud Director checks are under ",e.jsx(j,{to:`/p/${l}/findings`,children:"Health findings"})," (area Cloud Director)"]}),flush:!0,children:e.jsx(n,{rows:a.health,rowKey:(s,b)=>`${s.source_id}|${b}`,csv:"cloud-director-health",search:!0,cols:c(`
              name:Object:b
              kind:Kind
              org:Organization
              message:Message`),empty:"The collector reported nothing."})})]})]})}function ne(){return e.jsx(D,{children:e.jsx(ee,{})})}function se({node:l,d:a,pid:m,onClose:g}){const t=l.detail??{},v=[],h=[];if(l.kind==="edge"){const r=a.firewall.filter(d=>d.edge===t.name&&d.category==="User"),p=a.nat.filter(d=>d.edge===t.name);p.length&&h.push(e.jsxs("div",{children:[e.jsx("h3",{children:"NAT"}),e.jsx("ul",{className:"objlist",children:p.map((d,s)=>e.jsxs("li",{children:[d.type," ",d.name,": ",d.external_addresses,d.external_port?`:${d.external_port}`:""," → ",d.internal_addresses,d.internal_port?`:${d.internal_port}`:""]},s))})]},"nat")),r.length&&h.push(e.jsxs("div",{children:[e.jsx("h3",{children:"Firewall (user rules)"}),e.jsx("ul",{className:"objlist",children:r.map((d,s)=>e.jsxs("li",{children:[d.ord,". ",d.name,": ",d.action," ",d.direction," ",d.sources," → ",d.destinations," (",d.applications,")",d.ip_protocol!=="IPV4"?` [${d.ip_protocol}]`:""]},s))})]},"fw"));const y=a.ipsec.filter(d=>d.edge===t.name);y.length&&h.push(e.jsxs("div",{children:[e.jsx("h3",{children:"IPsec VPN"}),e.jsx("ul",{className:"objlist",children:y.map((d,s)=>e.jsxs("li",{children:[d.name,": ",d.local_networks," ⇄ ",d.remote_endpoint," (",d.remote_networks,")"]},s))})]},"ipsec"))}if(l.kind.startsWith("net_")){const r=a.vms.filter(p=>(p.net_ids??[]).includes(t.net_id));r.length&&h.push(e.jsxs("div",{children:[e.jsx("h3",{children:_(r.length,"VM")}),e.jsxs("ul",{className:"objlist",children:[r.slice(0,40).map(p=>e.jsxs("li",{children:[p.name," · ",p.vapp," · ",p.primary_ip??"no IP"]},`${p.vapp}|${p.name}`)),r.length>40&&e.jsxs("li",{children:["+",r.length-40," more"]})]})]},"vms"))}if(l.kind==="vapp"){const r=a.vms.filter(p=>p.vdc===t.vdc&&p.vapp===t.name);h.push(e.jsxs("div",{children:[e.jsx("h3",{children:_(r.length,"VM")}),e.jsx("ul",{className:"objlist",children:r.map(p=>e.jsxs("li",{children:[p.name," · ",p.status," · ",p.vcpus," vCPU / ",L(p.memory_mib)]},p.name))})]},"vms"))}return l.kind==="vm"&&t.vc_cluster&&t.vc_source&&h.push(e.jsxs("p",{children:["In vCenter: ",e.jsx("b",{children:t.vc_vm})," on ",e.jsx(j,{to:`/p/${m}/clusters/${t.vc_source}/${encodeURIComponent(t.vc_cluster)}`,children:t.vc_cluster}),t.cluster_readiness?e.jsxs(e.Fragment,{children:[" · VCF 9.1 readiness ",e.jsx(w,{status:t.cluster_readiness})]}):null]},"vc")),l.kind==="transit_gateway"&&t.firewall&&(v.push(e.jsxs(k,{kind:String(t.firewall).startsWith("skipped")?"warn":"info",children:["Firewall migration: ",t.firewall]},"fw")),(t.reasons?.length||t.stateful?.length)&&h.push(e.jsxs("p",{children:[t.model==="centralized"?"Centralized because of: ":"",[...t.reasons??[],...t.stateful??[]].join(", ")]},"why"))),l.kind==="vpc"&&t.note&&v.push(e.jsx(k,{kind:"warn",children:t.note},"note")),e.jsx(H,{title:l.label,sub:l.sub,onClose:g,children:e.jsxs("div",{className:"stack",style:{gap:14},children:[v,e.jsx(Z,{row:t,skip:["reasons","stateful","firewall","note"]}),h]})})}function E({title:l,hint:a,graph:m,d:g,pid:t,legend:v,levels:h}){const r=X(m),[p,y]=C.useState(null);return e.jsxs(i,{title:l,hint:a,children:[e.jsxs("div",{className:"stack",style:{gap:10},children:[e.jsxs("div",{className:"tg-toolbar",children:[h.map(d=>e.jsxs("button",{className:"btn sm",onClick:()=>r.all(d.cols),children:[e.jsx($,{name:"plus-circle"})," ",d.label]},d.label)),e.jsxs("button",{className:"btn sm",onClick:r.none,disabled:!r.expanded.size,children:[e.jsx($,{name:"minus-circle"})," Collapse all"]}),e.jsx("span",{style:{flex:1}}),e.jsx("div",{className:"tg-legend",children:v.map(([d,s])=>e.jsxs("span",{children:[e.jsx("i",{className:d}),s]},d))})]}),e.jsx(J,{graph:m,expanded:r.expanded,onToggle:r.toggle,selected:p?.id,onSelect:y,icons:Y,ariaLabel:l})]}),p&&e.jsx(se,{node:p,d:g,pid:t,onClose:()=>y(null)})]})}function te({d:l,pid:a}){const m=l.vcfa,g=m.design,t=[{key:"vcd",label:"Cloud Director",render:r=>e.jsxs(e.Fragment,{children:[e.jsx("b",{children:r.vcd})," ",e.jsxs("span",{className:"muted",children:["· ",u(r.count)]})]})},{key:"examples",label:"In this organization",className:"w-sm",render:r=>e.jsx("div",{className:"list-cell",children:r.examples||"–"})},{key:"vcfa",label:"VCF Automation 9.1",render:r=>e.jsx("b",{children:r.vcfa})},{key:"target",label:"Becomes",className:"w-sm",render:r=>e.jsx("div",{className:"list-cell",children:r.target||"–"})},{key:"how",label:"How",value:r=>["tool","partial","verify","rebuild","none"].indexOf(r.how),csv:r=>r.how_label,render:r=>e.jsx(Q,{how:r.how,text:r.how_label})},{key:"note",label:"Note",className:"w-lg"},{key:"count",label:"Count",hidden:!0}],v=c(`
    name:Subnet:b
    from:Org VDC network
    cidr:CIDR:mono
    type:Subnet type
    vpc:VPC
    vms:VMs:int
    why:Why`,{type:{render:r=>r.how==="tool"?r.type:e.jsx(w,{status:O[r.how],text:r.type})}}),h=m.regions.flatMap(r=>r.quotas.map(p=>({...p,region:r.name,pvdc:r.from})));return e.jsxs("div",{className:"stack",children:[e.jsx(k,{children:m.note}),e.jsx(i,{title:"Suggested design",hint:"From the organization's edge gateways, uplinks and addressing",children:e.jsxs("dl",{className:"facts",children:[e.jsx("dt",{children:"Organization"}),e.jsxs("dd",{children:[e.jsx("b",{children:m.organization})," · ",m.org_type]}),e.jsx("dt",{children:"External connection"}),e.jsxs("dd",{children:[e.jsx("b",{children:g.provider_gateway==="dedicated"?"Dedicated":g.provider_gateway==="none"?"None":"Shared"})," — ",g.provider_text]}),e.jsx("dt",{children:"Transit gateway"}),e.jsxs("dd",{children:[e.jsx("b",{children:g.tgw==="centralized"?"Centralized":"Distributed"})," — ",g.tgw_text,g.tgw_reasons?.length?e.jsxs("div",{className:"sub",children:["Edge services in use: ",g.tgw_reasons.join(", ")]}):null]}),e.jsx("dt",{children:"Connectivity"}),e.jsxs("dd",{children:[e.jsx("b",{children:g.connectivity_label})," — ",g.connectivity_text,g.exits?.length?e.jsxs("div",{className:"sub",children:["Exits today: ",g.exits.join(", ")]}):null]})]})}),e.jsx(E,{title:"VCF Automation tenant",graph:m.topology,d:l,pid:a,hint:"External connections → transit gateways (one per edge gateway) → VPCs (one per Org VDC or VDC group) → subnets → vSphere Namespaces (one per vApp). Click a box for details.",legend:[["k-tgw","transit gateway"],["k-vpc","VPC"],["k-subnet","subnet"],["k-ns","namespace"]],levels:[{label:"Show namespaces",cols:[4]}]}),e.jsx(i,{title:"Object mapping",hint:"Migration Tool: carried by the tool · Partial: closest construct · Verify: exists in 9.1, confirm in the migration guide · Rebuild: recreate in VCF Automation · No equivalent",flush:!0,children:e.jsx(n,{rows:m.mapping,cols:t,rowKey:r=>r.id,csv:`vcfa-mapping-${l.org.name}`})}),m.gaps.length>0&&e.jsx(i,{title:"Gaps and workarounds",flush:!0,children:e.jsx(n,{rows:m.gaps,rowKey:r=>r.id,csv:`vcfa-gaps-${l.org.name}`,cols:c(`
            title:Gap:b
            count:Count:int
            impact:Impact
            workaround:Workaround`,{impact:{className:""},workaround:{className:""}})})}),e.jsx(i,{title:"Regions and region quotas",hint:"Each Provider VDC becomes a region; each Org VDC becomes the organization's quota in it",flush:!0,children:e.jsx(n,{rows:h,rowKey:r=>`${r.region}|${r.from}`,csv:`vcfa-region-quotas-${l.org.name}`,cols:c(`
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
          note:Note`,{note:{className:""}})})}),e.jsx(i,{title:"Transit gateways",flush:!0,children:e.jsx(n,{rows:m.transit_gateways,rowKey:r=>r.name,csv:`vcfa-transit-gateways-${l.org.name}`,cols:c(`
          name:Transit gateway:b
          from:From edge gateway
          model:Model
          connections:External connections:list
          services:Services:list
          firewall:Firewall migration`,{firewall:{className:"",render:r=>String(r.firewall).startsWith("skipped")?e.jsx(w,{status:"remediate",text:r.firewall}):r.firewall}})})}),e.jsx(i,{title:"VPC subnets",flush:!0,children:e.jsx(n,{rows:m.subnets,rowKey:r=>r.name,csv:`vcfa-subnets-${l.org.name}`,cols:v,search:!0})}),e.jsx(i,{title:"vSphere Namespaces",hint:"One per vApp; names follow <Org VDC>-<vApp> as DNS labels",flush:!0,children:e.jsx(n,{rows:m.namespaces,rowKey:r=>r.name,csv:`vcfa-namespaces-${l.org.name}`,search:!0,cols:c(`
          name:Namespace:b
          vapp:From vApp
          region_quota:Region quota (Org VDC)
          vms:VMs:int
          vcpu:vCPU:int
          memory_gib:Memory GiB:int
          subnets:Subnets:list
          vm_classes:VM classes:list
          -storage_classes:Storage classes:list`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"IP blocks",flush:!0,children:e.jsx(n,{rows:m.ip_blocks,rowKey:r=>r.name,csv:`vcfa-ip-blocks-${l.org.name}`,cols:c(`
            name:IP block:b
            kind:Kind
            from:From IP Space
            cidrs:CIDRs:mono
            quota:Default quota:int`),empty:"No IP Spaces."})}),e.jsx(i,{title:"Content libraries",flush:!0,children:e.jsx(n,{rows:m.content_libraries,rowKey:r=>r.name,csv:`vcfa-content-libraries-${l.org.name}`,cols:c(`
            name:Content library:b
            from:From catalog
            templates:Templates:int
            media:Media:int`),empty:"No catalogs."})})]}),e.jsxs(i,{title:"Security and identity",children:[e.jsxs("dl",{className:"facts",children:[e.jsx("dt",{children:"Network security groups"}),e.jsx("dd",{children:m.security.network_security_groups?.join(", ")||"–"}),m.security.other_groups?.length?e.jsxs(e.Fragment,{children:[e.jsx("dt",{children:"Static / dynamic groups"}),e.jsxs("dd",{children:[m.security.other_groups.join(", ")," ",e.jsx("span",{className:"muted",children:"(not listed as supported by the firewall migration)"})]})]}):null,e.jsx("dt",{children:"Transit gateway firewall"}),e.jsxs("dd",{children:[u(m.security.tgw_firewall_rules)," user rules",m.security.edges_firewall_skipped?.length?`, migration skipped for ${m.security.edges_firewall_skipped.join(", ")}`:""]}),e.jsx("dt",{children:"Distributed firewall"}),e.jsx("dd",{children:m.security.dfw_rules?`${u(m.security.dfw_rules)} rules to recreate as vDefend policies`:"–"}),e.jsx("dt",{children:"Identity providers"}),e.jsx("dd",{children:m.identity.providers?.map(r=>r==="INTEGRATED"?"local":r).join(", ")||"–"}),m.identity.local_users?.length?e.jsxs(e.Fragment,{children:[e.jsx("dt",{children:"Local users"}),e.jsx("dd",{children:m.identity.local_users.join(", ")})]}):null,e.jsx("dt",{children:"Groups"}),e.jsx("dd",{children:m.identity.groups?.join(", ")||"–"})]}),e.jsx("div",{className:"row",style:{marginTop:12,gap:14,flexWrap:"wrap"},children:Object.entries(m.sources).filter(([,r])=>r).map(([r,p])=>e.jsxs("a",{href:p,target:"_blank",rel:"noopener",children:[r.replace(/_/g," ")," ",e.jsx($,{name:"external",size:12})]},r))})]})]})}function re(){const l=P(),{sourceId:a,name:m}=U(),g=`cloud-director/org?source=${a}&name=${encodeURIComponent(m??"")}`,{data:t,error:v}=S(g),[h,r]=C.useState("topology"),[p,y]=C.useState("edges"),d=C.useMemo(()=>c(`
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
    -created:Created:date`,{cluster_readiness:{render:o=>o.cluster_readiness?e.jsx(w,{status:o.cluster_readiness}):e.jsx("span",{className:"muted",children:o.vc_match==="matched"?"–":o.vc_match})},vc_cluster:{render:o=>o.vc_cluster?e.jsx(j,{to:`/p/${l}/clusters/${o.vc_source}/${encodeURIComponent(o.vc_cluster)}`,children:o.vc_cluster}):e.jsx("span",{className:"muted",children:"–"})}}),[l]);if(v)return e.jsxs("div",{className:"page",children:[e.jsx(G,{error:v}),e.jsx("p",{children:e.jsx(j,{to:`/p/${l}/cloud-director`,children:"Back to Cloud Director"})})]});if(!t)return e.jsx(A,{what:m??"Organization"});const s=t.org,b=t.vcfa,T=[{key:"topology",label:"Tenant topology"},{key:"vcfa",label:"VCF Automation",count:b.gaps.length||void 0},{key:"vdcs",label:"Org VDCs",count:t.vdcs.length},{key:"networks",label:"Networks",count:t.networks.length},{key:"services",label:"Edge services",count:t.edges.length},{key:"workloads",label:"vApps & VMs",count:t.vms.length},{key:"catalogs",label:"Catalogs",count:t.catalogs.length},{key:"identity",label:"Identity",count:t.users.length},{key:"checks",label:"Migration checks",count:t.checks.length}],N={edges:[t.edges,`name:Edge gateway:b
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
-ip_protocol:IP`],groups:[[...t.firewall_groups,...t.app_ports.map(o=>({...o,type:`Port profile (${String(o.scope).toLowerCase()})`,ip_addresses:o.ports}))],`name:Name:b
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
system_owned:System:bool`],lb:[[...t.lb_services.map(o=>({...o,kind:"Virtual service"})),...t.lb_pools.map(o=>({...o,kind:"Pool",vip:`${o.members} members (${o.up_members} up)`}))],`edge:Edge gateway:b
kind:Kind
name:Name
vip:Virtual IP / members:mono
ports:Ports
pool:Pool
se_group:Service engine group
health:Health`]};return e.jsxs("div",{className:"page",children:[e.jsx(V,{title:e.jsxs(e.Fragment,{children:[s.name," ",s.display_name&&s.display_name!==s.name?e.jsxs("span",{className:"muted",style:{fontWeight:400},children:["· ",s.display_name]}):null]}),sub:e.jsxs(e.Fragment,{children:[e.jsx(j,{to:`/p/${l}/cloud-director`,children:"Cloud Director"})," › organization · VCF Automation migration ",e.jsx(z,{v:t.verdict})]})}),e.jsxs("div",{className:"stack",children:[e.jsxs("div",{className:"grid gauto",children:[e.jsx(x,{label:"Org VDCs",value:u(s.vdcs),foot:`${(s.pvdcs??[]).join(", ")}${s.vdc_groups?` · ${_(s.vdc_groups,"VDC group")}`:""}`}),e.jsx(x,{label:"Workloads",value:u(s.vms),unit:"VMs",foot:`${u(s.vms_on)} on · ${_(s.vapps,"vApp")} · ${u(s.vcpu_on)} vCPU on`}),e.jsx(x,{label:"Networks",value:u(s.networks),foot:`${u(s.routed_nets)} routed · ${u(s.isolated_nets)} isolated · ${u(s.imported_nets)} imported`}),e.jsx(x,{label:"Edge gateways",value:u(s.edges),foot:`${u(s.nat_rules)} NAT · ${u(s.fw_rules)} firewall · ${u(s.ipsec_tunnels)} IPsec · ${u(s.lb_services)} LB`}),e.jsx(x,{label:"VCF Automation",value:`${u(b.namespaces.length)} namespaces`,foot:`${_(b.vpcs.length,"VPC")} · ${_(b.transit_gateways.length,"transit gateway")} · ${_(b.gaps.length,"gap")}`})]}),t.checks.filter(o=>o.readiness==="blocker").length>0&&e.jsx(k,{kind:"crit",children:t.checks.filter(o=>o.readiness==="blocker").map(o=>o.detail).join(" ")}),e.jsx(I,{value:h,onChange:r,tabs:T}),h==="topology"&&e.jsx(E,{title:"Tenant topology",graph:t.topology,d:t,pid:l,hint:"Provider gateways → edge gateways → Org VDCs and VDC groups → networks → vApps → VMs. Expand a network for its vApps and a vApp for its VMs; click a box for details.",legend:[["k-pgw","provider gateway"],["k-edge","edge gateway"],["k-vdc","Org VDC / VDC group"],["k-routed","routed"],["k-iso","isolated"],["k-imp","imported"],["k-vapp","vApp"]],levels:[{label:"Show vApps",cols:[4]},{label:"Show VMs",cols:[4,5]}]}),h==="vcfa"&&e.jsx(te,{d:t,pid:l}),h==="vdcs"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"Org VDCs",hint:"Each becomes a region quota in VCF Automation",flush:!0,children:e.jsx(n,{rows:t.vdcs,rowKey:o=>o.name,csv:`org-vdcs-${s.name}`,cols:c(`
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
                -clusters:vCenter clusters:list`)})}),t.vdc_groups.length>0&&e.jsx(i,{title:"VDC groups",flush:!0,children:e.jsx(n,{rows:t.vdc_groups,rowKey:o=>o.name,csv:`vdc-groups-${s.name}`,cols:c(`
                  name:VDC group:b
                  type:Type
                  vdcs:Org VDCs
                  dfw:Distributed firewall:bool
                  local_egress:Local egress:bool
                  status:Status`)})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"Storage policies",hint:"Become storage classes",flush:!0,children:e.jsx(n,{rows:t.storage_policies,rowKey:o=>`${o.vdc}|${o.name}`,csv:`vdc-storage-policies-${s.name}`,cols:c(`
                  vdc:Org VDC:b
                  name:Policy
                  is_default:Default:bool
                  used_mib:Used:mib
                  limit_mib:Limit:mib
                  used_pct:Used %:pct`)})}),e.jsx(i,{title:"VM policies",hint:"Sizing policies become VM classes",flush:!0,children:e.jsx(n,{rows:t.vm_policies,rowKey:o=>`${o.vdc}|${o.policy}`,csv:`vdc-vm-policies-${s.name}`,cols:c(`
                  vdc:Org VDC:b
                  policy:Policy
                  sizing_only:Sizing:bool
                  is_default:Default:bool`)})})]})]}),h==="networks"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"Org VDC networks",flush:!0,children:e.jsx(n,{rows:t.networks,rowKey:o=>String(o.net_id),csv:`org-vdc-networks-${s.name}`,search:!0,cols:c(`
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
                -status:Status`,{kind:{render:o=>o.kind==="routed"?"routed":e.jsx(w,{status:o.kind==="isolated"?"na":"review",text:o.kind})}})})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"Provider gateways",flush:!0,children:e.jsx(n,{rows:t.provider_gateways,rowKey:o=>o.name,csv:`provider-gateways-${s.name}`,cols:c(`
                  name:Provider gateway:b
                  backing_kind:Backing
                  gateway_cidr:Gateway CIDR:mono
                  dedicated:Dedicated:bool`)})}),e.jsx(i,{title:"IP Spaces",hint:"Private ones are this organization's; public and shared spaces are the provider's",flush:!0,children:e.jsx(n,{rows:t.ip_spaces,rowKey:o=>o.name,csv:`ip-spaces-${s.name}`,cols:c(`
                  name:IP Space:b
                  type:Type
                  internal_scopes:Internal scopes:mono
                  route_adv:Advertised:bool`)})})]})]}),h==="services"&&e.jsx(i,{title:"Edge services",actions:e.jsx(B,{value:p,onChange:y,label:"Service",options:[{key:"edges",label:"Edge gateways"},{key:"nat",label:`NAT (${t.nat.length})`},{key:"firewall",label:`Firewall (${t.firewall.length})`},{key:"dfw",label:`Distributed FW (${t.dfw.length})`},{key:"groups",label:"Groups & profiles"},{key:"ipsec",label:`IPsec (${t.ipsec.length})`},{key:"routes",label:`Routes (${t.routes.length})`},{key:"lb",label:`Load balancer (${t.lb_services.length})`}]}),flush:!0,children:e.jsx(n,{rows:N[p][0],rowKey:(o,f)=>`${p}|${f}`,csv:`${p}-${s.name}`,search:!0,cols:c(N[p][1])},p)}),h==="workloads"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"vApps",hint:"Each becomes a vSphere Namespace",flush:!0,children:e.jsx(n,{rows:t.vapps,rowKey:o=>`${o.vdc}|${o.name}`,csv:`vapps-${s.name}`,search:!0,cols:c(`
                name:vApp:b
                vdc:Org VDC
                status:Status
                vms:VMs:int
                vcpus:vCPU:int
                memory_mib:Memory:mib
                storage_mib:Storage:mib
                owner:Owner
                expired:Lease expired:bool
                -created:Created:date`)})}),e.jsx(i,{title:"VMs",hint:"With the vCenter cluster VEAT matched (MoRef, else the name in vCenter) and that cluster's VCF 9.1 readiness",flush:!0,children:e.jsx(n,{rows:t.vms,rowKey:o=>`${o.vdc}|${o.vapp}|${o.name}`,csv:`vms-${s.name}`,search:!0,cols:d,maxHeight:640})})]}),h==="catalogs"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"Catalogs",hint:"Become content libraries; vApp templates become OVA items",flush:!0,children:e.jsx(n,{rows:t.catalogs,rowKey:o=>o.name,csv:`catalogs-${s.name}`,cols:c(`
                name:Catalog:b
                owner:Owner
                templates:Templates:int
                media:Media:int
                published:Published:bool
                shared:Shared:bool`)})}),e.jsx(i,{title:"vApp templates and media",flush:!0,children:e.jsx(n,{rows:[...t.templates.map(o=>({...o,kind:"vApp template"})),...t.media.map(o=>({...o,kind:`Media (${o.media_type??"?"})`}))],rowKey:(o,f)=>`${o.kind}|${o.name}|${f}`,csv:`catalog-items-${s.name}`,cols:c(`
                name:Item:b
                kind:Kind
                catalog:Catalog
                storage_policy:Storage policy
                gold_master:Gold master:bool
                size_mib:Size:mib
                created:Created:date`)})}),t.named_disks.length>0&&e.jsx(i,{title:"Named disks",flush:!0,children:e.jsx(n,{rows:t.named_disks,rowKey:o=>o.name,csv:`named-disks-${s.name}`,cols:c(`
                  name:Named disk:b
                  vdc:Org VDC
                  size_mib:Size:mib
                  storage_policy:Storage policy
                  attached_vms:Attached VMs:int
                  shareable:Shareable:bool`)})})]}),h==="identity"&&e.jsxs(e.Fragment,{children:[e.jsx(i,{title:"Users",hint:"E-mail addresses and passwords are never collected",flush:!0,children:e.jsx(n,{rows:t.users,rowKey:o=>o.username,csv:`users-${s.name}`,search:!0,cols:c(`
                username:User:b
                full_name:Name
                provider_type:Provider
                roles:Roles
                role_from_group:Role from group:bool
                enabled:Enabled:bool
                locked:Locked:bool`,{provider_type:{render:o=>o.provider_type==="INTEGRATED"?"local":o.provider_type}})})}),e.jsxs("div",{className:"grid g2",children:[e.jsx(i,{title:"Groups",flush:!0,children:e.jsx(n,{rows:t.groups,rowKey:o=>o.name,csv:`groups-${s.name}`,cols:c(`name:Group:b
role:Role
provider_type:Provider`),empty:"No groups."})}),e.jsx(i,{title:"Roles",flush:!0,children:e.jsx(n,{rows:t.roles,rowKey:o=>o.name,csv:`roles-${s.name}`,cols:c(`name:Role:b
read_only:Read only:bool
description:Description`)})})]}),e.jsx(i,{title:"Organization settings",flush:!0,children:e.jsx(n,{rows:t.settings,rowKey:(o,f)=>String(f),csv:`org-settings-${s.name}`,cols:c(`area:Area
setting:Setting:mono
value:Value`)})})]}),h==="checks"&&e.jsx(i,{title:"VCF Automation migration checks",hint:"This organization's findings plus the provider-wide ones",flush:!0,children:e.jsx(F,{rows:t.checks,csv:`vcfa-checks-${s.name}`})}),t.health.length>0&&h==="checks"&&e.jsx(i,{title:"Health reported by the collector",flush:!0,children:e.jsx(n,{rows:t.health,rowKey:(o,f)=>String(f),csv:`health-${s.name}`,cols:c(`name:Object:b
kind:Kind
message:Message`)})})]})]})}function le(){return e.jsx(D,{children:e.jsx(re,{})})}export{F as CheckTable,le as CloudOrg,ne as default};

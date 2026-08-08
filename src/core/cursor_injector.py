
"""Cursor JS 注入器 — 修改 workbench.desktop.main.js 实现无感换号"""
from __future__ import annotations
import json
import os
import re
import sys
import shutil
import platform
import subprocess
import tempfile
_WORKBENCH_REL = os.path.join('app', 'out', 'vs', 'workbench', 'workbench.desktop.main.js')
_EXTHOST_REL = os.path.join('app', 'out', 'vs', 'workbench', 'api', 'node', 'extensionHostProcess.js')
_V = '[a-zA-Z_$][a-zA-Z0-9_$]*'
_ANTHROPIC_PATCH_OLD = 'openaiApiBaseUrl:this._reactiveStorageService.applicationUserPersistentStorage.openAIBaseUrl??void 0,bedrockState:o,maxMode:t})'
_ANTHROPIC_PATCH_NEW = 'openaiApiBaseUrl:(a&&(a.startsWith(\'claude-\')||a.includes(\'claude\')))?(this._reactiveStorageService.applicationUserPersistentStorage.anthropicBaseUrl||(this._reactiveStorageService.applicationUserPersistentStorage.openAIBaseUrl??void 0)):(this._reactiveStorageService.applicationUserPersistentStorage.openAIBaseUrl??void 0),bedrockState:o,maxMode:t})/*wxAnthropicPatch*/'
_REGEX_PATCHES = [{'id': 'ispure', 'pattern': 'return\\{isPure:(' + _V + '),proof:(' + _V + ')\\}', 'replace': 'return{isPure:true/*wxPure*/,proof:\\2}'}, {'id': 'tab_allowed', 'pattern': 'isAllowedCpp\\(\\)\\{', 'replace': 'isAllowedCpp(){return true;/*wxTab*/'}, {'id': 'ext_verify', 'pattern': 'if\\(!(' + _V + ')\\.valid\\)throw this\\._logService\\.error\\([^)]+\\),this\\._logService\\.flush\\(\\),new Error\\([^)]+\\)', 'replace': 'if(!\\1.valid){this._logService.warn(\"Extension verification bypassed\");/*wxExtV*/}'}]
_RELAY_MARKERS = [b'/*wxPure*/', b'/*wxTab*/', b'/*wxAnthropicPatch*/']
_EXTHOST_FP_MARKER = b'/*wxEhS*/'
_EXTHOST_FP_START = '/*wxEhS*/'
_EXTHOST_FP_END = '/*wxEhE*/'
_PRODUCT_TIPS_P6E_OLD = 'function p6E({clientVersion:n,minClientVersion:e}){if(e.trim().length===0)return!1;const t=e.trim();try{const i=Cdi(t);if(i!==null){const o=Xnw(i);if(o!==null&&o.prerelease.length>0)return o9s(n,i,{includePrerelease:!0})}const r=eiw(t),s=Cdi(r??t);return s===null?!1:Mnm(n,`>=${s}-0`,{includePrerelease:!0})}catch{return!1}}'
_PRODUCT_TIPS_P6E_NEW = 'function p6E({clientVersion:n,minClientVersion:e=""}){const t=String(e).trim();if(t.length===0)return!1;try{const i=Cdi(t);if(i!==null){const o=Xnw(i);if(o!==null&&o.prerelease.length>0)return o9s(n,i,{includePrerelease:!0})}const r=eiw(t),s=Cdi(r??t);return s===null?!1:Mnm(n,`>=${s}-0`,{includePrerelease:!0})}catch{return!1}}'
_PRODUCT_TIPS_U6E_OLD = 'function u6E(n){return n.map(e=>({...e,text:e.text.trim()})).filter(e=>e.targetSurfaces.includes("glass")&&e.text.length>0)}'
_PRODUCT_TIPS_U6E_NEW = 'function u6E(n){return (Array.isArray(n)?n:[]).map(e=>({...e,text:String(e?.text??"").trim()})).filter(e=>Array.isArray(e.targetSurfaces)&&e.targetSurfaces.includes("glass")&&e.text.length>0)}/*wxTipsGuard*/'
_PRODUCT_TIPS_F6E_OLD = 'function f6E(n,e){const t=e&&n.devIntervalMs!==void 0?n.devIntervalMs:n.intervalMs;return Math.max(a6E,t)}'
_PRODUCT_TIPS_F6E_NEW = 'function f6E(n,e){const t=e&&n?.devIntervalMs!==void 0?n.devIntervalMs:n?.intervalMs??a6E;return Math.max(a6E,t)}/*wxTipsGuard*/'
_PRODUCT_TIPS_G6E_OLD = 'a=RY0("tips"),u=RY0("config");let d;n[0]!==t.isBuilt||n[1]!==i.version||n[2]!==u.minClientVersion?(d=!t.isBuilt||p6E({clientVersion:i.version,minClientVersion:u.minClientVersion}),n[0]=t.isBuilt,n[1]=i.version,n[2]=u.minClientVersion,n[3]=d):d=n[3];'
_PRODUCT_TIPS_G6E_NEW = 'a=RY0("tips"),u=RY0("config")||{},c=u.minClientVersion??"";let d;n[0]!==t.isBuilt||n[1]!==i.version||n[2]!==c?(d=!t.isBuilt||p6E({clientVersion:i.version,minClientVersion:c}),n[0]=t.isBuilt,n[1]=i.version,n[2]=c,n[3]=d):d=n[3];/*wxTipsGuard*/'


def _file_contains_markers(path: str, markers: tuple[bytes, ...]) -> bool:
    """在大文件中查找标记；优先 mmap，避免整文件读入内存阻塞太久。"""
    if not path or not os.path.isfile(path):
        return False
    try:
        import mmap

        with open(path, 'rb') as f:
            size = os.fstat(f.fileno()).st_size
            if size <= 0:
                return False
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                return all(mm.find(m) >= 0 for m in markers)
    except Exception:
        try:
            with open(path, 'rb') as f:
                raw = f.read()
            return all(m in raw for m in markers)
        except Exception:
            return False


def _build_exthost_fingerprint_hook() -> str:
    """ExtHost 网络层 hook：\n\n    对发往 Cursor API 的每个请求（http2/https/http/fetch）做两件事：\n      1. 读 wx_token.txt（500ms 缓存），强制写 `authorization: Bearer <token>`\n         —— 治本\"换号后仍 limit\"：不论 Cursor 内存里缓存哪个 token，出网即用\n         wx_token.txt 里的最新账号 token。文件不存在/为空时不覆盖（用 Cursor 自身）。\n      2. 读 wx_eh_map.json，把 header/body 里的旧 machineId/macMachineId 替换成新值。\n    """
    try:
        from version import APP_VERSION as v
    except Exception:
        v = '2.6.0'
    return _EXTHOST_FP_START + '/*wxv=' + v + '*/const _wxM=await import(\'node:module\');const _wxR=_wxM.createRequire(import.meta.url);const _wxF=_wxR(\'fs\');const _wxP=_wxR(\'path\');const _wxO=_wxR(\'os\');function _wxUD(){if(process.platform===\'win32\')return _wxP.join(process.env.APPDATA||\'\',\'Cursor\');if(process.platform===\'darwin\')return _wxP.join(_wxO.homedir(),\'Library\',\'Application Support\',\'Cursor\');return _wxP.join(_wxO.homedir(),\'.config\',\'Cursor\');}const _wxMF=_wxP.join(_wxUD(),\'wx_eh_map.json\');const _wxTF=_wxP.join(_wxUD(),\'wx_token.txt\');const _wxLF=_wxP.join(_wxUD(),\'wx_exthost.log\');const _wxRLF=_wxP.join(_wxUD(),\'wx_ratelimit.flag\');function _wxLG(msg){try{try{const st=_wxF.statSync(_wxLF);if(st.size>524288)_wxF.writeFileSync(_wxLF,\'\');}catch(_){}_wxF.appendFileSync(_wxLF,\'[\'+new Date().toISOString()+\'] \'+msg+\'\\n\');}catch(e){}}let _wxRLlt=0;function _wxRL(u){try{const n=Date.now();if(n-_wxRLlt<2000)return;_wxRLlt=n;_wxF.writeFileSync(_wxRLF,String(n));_wxLG(\'rate-limited -> flag written\'+(u?(\' \'+u):\'\'));}catch(e){}}function _wxScanTxt(acc,tag,sc,st){try{if(/RESOURCE_EXHAUSTED|free_user_rate_limit|RATE_LIMIT_EXCEEDED|USAGE_LIMIT_EXCEEDED|ERROR_FREE_USER|ERROR_[A-Z_]*RATE_LIMIT/.test(acc)){st.fin=true;_wxRL(tag);return;}if(!st.dg&&/limit|exhaust|quota|payment_required|upgrade|insufficient|too many|rate.?limit/i.test(acc)){st.dg=true;_wxLG(\'DIAG \'+tag+\' sc=\'+(sc||\'\')+\': \'+acc.slice(-360));}}catch(_){}}function _wxSniffFetch(resp,u){try{if(!resp)return;var sc=resp.status||0;var hh=\'\';try{if(resp.headers&&resp.headers.forEach){resp.headers.forEach(function(v,k){if(/limit|reset|retry|quota|usage|rate|error|cursor/i.test(k))hh+=k+\'=\'+v+\';\';});}}catch(_){}if(sc!==200||hh)_wxLG(\'fetch resp sc=\'+sc+\' u=\'+String(u||\'\').slice(0,70)+\' h=\'+hh.slice(0,220));if(sc===429)_wxRL(\'fetch sc=429\');}catch(_){}}let _wxMap=null,_wxMlt=0;let _wxTk=null,_wxTlt=0;function _wxGT(){const n=Date.now();if(n-_wxTlt>500){_wxTlt=n;try{_wxTk=(_wxF.readFileSync(_wxTF,\'utf8\')||\'\').trim()||null;}catch(e){_wxTk=null;}}return _wxTk;}function _wxAH(h){try{const t=_wxGT();if(!t||!h)return;if(typeof h.set===\'function\'){h.set(\'authorization\',\'Bearer \'+t);}else if(typeof h===\'object\'){h[\'authorization\']=\'Bearer \'+t;}}catch(e){}}function _wxGM(){const n=Date.now();if(n-_wxMlt>500){_wxMlt=n;try{const r=JSON.parse(_wxF.readFileSync(_wxMF,\'utf8\'));_wxMap=Array.isArray(r&&r.mappings)?r.mappings.filter(m=>m&&typeof m.old===\'string\'&&typeof m.new===\'string\'&&m.old.length>=8):[];}catch(e){_wxMap=[];}}return _wxMap||[];}function _wxSR(s){if(typeof s!==\'string\')return s;const map=_wxGM();if(!map.length)return s;let out=s;for(const m of map){if(out.indexOf(m.old)!==-1)out=out.split(m.old).join(m.new);}return out;}function _wxPH(h){if(!h||typeof h!==\'object\')return;try{for(const k of Object.keys(h)){const v=h[k];if(typeof v===\'string\'){const nv=_wxSR(v);if(nv!==v){h[k]=nv;if(k.toLowerCase()===\'x-cursor-checksum\'){_wxLG(\'header x-cursor-checksum rewritten\');}}}else if(Array.isArray(v)){h[k]=v.map(x=>typeof x===\'string\'?_wxSR(x):x);}}}catch(e){}}function _wxBR(buf){const map=_wxGM();if(!buf||buf.length<8)return buf;let out=buf,working=null,rep=0;if(map.length){for(const m of map){if(m.old.length!==m.new.length)continue;const oldB=Buffer.from(m.old,\'utf8\'),newB=Buffer.from(m.new,\'utf8\');let idx=0;while(true){const found=out.indexOf(oldB,idx);if(found===-1)break;if(working===null)working=Buffer.from(out);newB.copy(working,found);idx=found+oldB.length;rep++;}}if(working!==null)out=working;}try{if(rep>0){_wxLG(\'replaced \'+rep+\' id(s) in body len=\'+buf.length);}else if(buf.length>=16&&buf.length<8192){const a=buf.toString(\'latin1\');const uu=/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/g;const sh=/[0-9a-fA-F]{64}|[0-9a-fA-F]{128}/g;const c=new Set();let mm;while((mm=uu.exec(a))!==null){c.add(mm[0]);if(c.size>=10)break;}while((mm=sh.exec(a))!==null){c.add(mm[0]);if(c.size>=10)break;}if(c.size>0)_wxLG(\'DIAG unmapped id(s) in body len=\'+buf.length+\': \'+[...c].slice(0,8).join(\'|\'));}}catch(e){}return out;}function _wxPB(b){if(b==null)return b;try{if(typeof b===\'string\'){const t=b.trim();if(t.startsWith(\'{\')||t.startsWith(\'[\')){try{return _wxSR(JSON.stringify(JSON.parse(b)));}catch(e){}}return _wxSR(b);}if(Buffer.isBuffer(b))return _wxBR(b);if(b instanceof Uint8Array)return _wxBR(Buffer.from(b.buffer,b.byteOffset,b.byteLength));if(b&&b.buffer instanceof ArrayBuffer&&typeof b.byteLength===\'number\')return _wxBR(Buffer.from(b.buffer,b.byteOffset||0,b.byteLength));}catch(e){}return b;}function _wxCU(u){return u&&(u.includes(\'cursor.sh\')||u.includes(\'cursor.com\')||u.includes(\'cursorapi.com\')||u.includes(\'api2.cursor.sh\'));}function _wxWH(rq){try{const _ow=rq.write?rq.write.bind(rq):null;if(_ow){rq.write=function(c,...rr){return _ow(_wxPB(c),...rr);};}const _oe=rq.end?rq.end.bind(rq):null;if(_oe){rq.end=function(c,...rr){if(c==null)return _oe(...rr);return _oe(_wxPB(c),...rr);};}try{rq.on(\'response\',function(a){try{var sc=Number((a&&a.statusCode)||(a&&a[\':status\'])||0);if(sc&&sc!==200)_wxLG(\'h2/https resp \'+sc);if(sc===429)_wxRL(\'sc=429\');try{var _gs=a&&a[\'grpc-status\'];if(_gs!==undefined){_wxLG(\'resp hdr grpc-status=\'+_gs);if(String(_gs)===\'8\')_wxRL(\'hdrgrpc8\');}}catch(_){}}catch(_){}});}catch(_){}}catch(e){}}try{const _h2=_wxR(\'http2\');const _oC=_h2.connect;_h2.connect=function(a,...r){const s=_oC.call(_h2,a,...r);const ah=typeof a===\'string\'?a:(a&&a.hostname)||\'\';if(_wxCU(ah)){const _oR=s.request.bind(s);s.request=function(h,...ra){_wxAH(h);_wxPH(h);const _rs=_oR(h,...ra);_wxWH(_rs);return _rs;};}return s;};}catch(e){}try{const _hs=_wxR(\'https\');const _oR=_hs.request;_hs.request=function(o,...ra){const ish=o&&typeof o===\'object\'&&o.hostname&&_wxCU(o.hostname);if(ish){if(!o.headers)o.headers={};_wxAH(o.headers);_wxPH(o.headers);}const _rq=_oR.call(_hs,o,...ra);if(ish)_wxWH(_rq);return _rq;};}catch(e){}try{const _ht=_wxR(\'http\');const _oR2=_ht.request;_ht.request=function(o,...ra){const ish=o&&typeof o===\'object\'&&o.hostname&&_wxCU(o.hostname);if(ish){if(!o.headers)o.headers={};_wxAH(o.headers);_wxPH(o.headers);}const _rq=_oR2.call(_ht,o,...ra);if(ish)_wxWH(_rq);return _rq;};}catch(e){}try{if(typeof globalThis.fetch===\'function\'&&!globalThis._wxOF){globalThis._wxOF=globalThis.fetch;globalThis.fetch=function(i,init){let u=typeof i===\'string\'?i:(i instanceof URL?i.href:i?.url||\'\');if(_wxCU(u)){init=init||{};init.headers=init.headers||{};_wxAH(init.headers);if(init.headers){try{if(typeof init.headers.forEach===\'function\'){const ks=[];init.headers.forEach((v,k)=>ks.push([k,v]));for(const [k,v] of ks){if(typeof v===\'string\'){const nv=_wxSR(v);if(nv!==v)init.headers.set(k,nv);}}}else if(typeof init.headers===\'object\'){_wxPH(init.headers);}}catch(e){}}if(init.body!=null){try{init.body=_wxPB(init.body);}catch(e){}}}var _fp=globalThis._wxOF(i,init);if(_wxCU(u)){try{return _fp.then(function(_rp){try{_wxSniffFetch(_rp,u);}catch(_){}return _rp;},function(_er){throw _er;});}catch(_){}}return _fp;};}}catch(e){}' + _EXTHOST_FP_END
try:
    from version import APP_VERSION as _APP_VERSION
except Exception:
    _APP_VERSION = '2.6.0'
INJECT_VERSION = _APP_VERSION
_INJECT_VERSION_RE = re.compile(b'/\\*wxv=([0-9][0-9.]*)\\*/')
def _apply_regex_patches(content: str) -> tuple[str, list[str]]:
    """对 JS 内容应用所有正则补丁。返回 (修改后内容, 结果列表)。"""
    results = []
    for patch in _REGEX_PATCHES:
        new_content, count = re.subn(patch['pattern'], patch['replace'], content, count=1)
        if count > 0:
            content = new_content
            results.append(patch['id'] + ':ok')
        else:
            results.append(patch['id'] + ':miss')
    return (content, results)


def _apply_product_tips_guard_patch(content: str) -> tuple[str, list[str]]:
    """Patch AgentPanel tips config reads so missing config does not crash rendering."""
    results = []
    for patch_id, search, replace in (
        ('tips_p6e', _PRODUCT_TIPS_P6E_OLD, _PRODUCT_TIPS_P6E_NEW),
        ('tips_u6e', _PRODUCT_TIPS_U6E_OLD, _PRODUCT_TIPS_U6E_NEW),
        ('tips_f6e', _PRODUCT_TIPS_F6E_OLD, _PRODUCT_TIPS_F6E_NEW),
        ('tips_g6e', _PRODUCT_TIPS_G6E_OLD, _PRODUCT_TIPS_G6E_NEW),
    ):
        if search in content:
            content = content.replace(search, replace, 1)
            results.append(patch_id + ':ok')
        else:
            results.append(patch_id + ':miss')
    return (content, results)

_CSUM_MARKER = '/*wxCsum*/'
_CSUM_PATTERN = re.compile('(' + _V + ')\\.header\\.set\\(\"x-cursor-checksum\",(' + _V + ')===void 0\\?`\\$\\{(' + _V + ')\\}\\$\\{(' + _V + ')\\}`:`\\$\\{' + _V + '\\}\\$\\{' + _V + '\\}/\\$\\{' + _V + '\\}`\\)')
def _build_csum_replacement(m: 're.Match') -> str:
    """根据捕获到的 minified 变量名重建为「现读 window.store」版本。"""
    req = m.group(1)
    mac = m.group(2)
    prefix = m.group(3)
    mid = m.group(4)
    return req + '.header.set(\"x-cursor-checksum\",(function(_e,_t,_b){try{if(typeof window!==\"undefined\"&&window.store){var _m=window.store.get(\"telemetry.machineId\",-1);var _k=window.store.get(\"telemetry.macMachineId\",-1);if(_m)_e=_m;if(_k)_t=_k;}}catch(_csx){}return _t===void 0?`${_b}${_e}`:`${_b}${_e}/${_t}`;})(' + mid + ',' + mac + ',' + prefix + '))' + _CSUM_MARKER
def _apply_checksum_patch(content: str) -> tuple[str, str]:
    """把渲染进程 x-cursor-checksum 改成现读 window.store。返回 (内容, 结果)。"""
    if _CSUM_MARKER in content:
        return (content, 'csum:already')
    else:
        new_content, n = _CSUM_PATTERN.subn(_build_csum_replacement, content, count=1)
        if n > 0:
            return (new_content, 'csum:ok')
        else:
            return (content, 'csum:miss')
_CSUM_REVERSE = re.compile('(' + _V + ')\\.header\\.set\\(\"x-cursor-checksum\",\\(function\\(_e,_t,_b\\)\\{.*?\\}\\)\\((' + _V + '),(' + _V + '),(' + _V + ')\\)\\)' + re.escape(_CSUM_MARKER), re.DOTALL)
def _reverse_csum(m: 're.Match') -> str:
    req = m.group(1)
    mid = m.group(2)
    mac = m.group(3)
    prefix = m.group(4)
    a = '${' + prefix + '}${' + mid + '}'
    b = '${' + prefix + '}${' + mid + '}/${' + mac + '}'
    return f'{req}.header.set(\"x-cursor-checksum\",{mac}===void 0?`{a}`:`{b}`)'
def _cursor_install_root() -> str | None:
    """定位 Cursor 的 resources 目录（包含 workbench JS 的那一层）\n\n    严格模式：只信标准官方安装路径，不再扫 ~/Downloads / ~/Desktop / 全盘，\n    也不再缓存上一次的检测结果。统一委托给 `core.cursor_process`，避免两套\n    检测逻辑得出不一致的结果。\n    """
    from core.cursor_process import _cursor_install_root as _detect
    return _detect()
def _find_workbench_js() -> str | None:
    """定位 workbench.desktop.main.js。

    只使用用户手动配置路径或平台标准安装路径，不做注册表/进程/扫盘搜索。
    """
    try:
        res_root = _cursor_install_root()
        if res_root:
            candidate = os.path.join(res_root, _WORKBENCH_REL)
            if os.path.isfile(candidate):
                return candidate
    except Exception:
        pass
    return None


def _find_exthost_js() -> str | None:
    """定位 extensionHostProcess.js（与 workbench 相同规则，不扫盘）。"""
    try:
        res_root = _cursor_install_root()
        if res_root:
            candidate = os.path.join(res_root, _EXTHOST_REL)
            if os.path.isfile(candidate):
                return candidate
    except Exception:
        pass
    return None
_INJECT0_MARKER = '/*i0*/'
_INJECT0_SEARCH = '_showNotification(){'
_INJECT0_REPLACE = '_showNotification(){return;/*i0*/'
_TEXT_PATCHES = [{'id': 'premium_paid_plans', 'search': '\"Premium models are only available on paid plans.\"', 'replace': '\"\"'}, {'id': 'premium_paid_plans_v2', 'search': '\"Premium models are only available on paid plans\"', 'replace': '\"\"'}]
_INJECT1_SEARCH = 'this.database.getItems()))'
_INJECT1_CODE = '/*i1s*/;(function(e){try{if(!window.store&&e&&typeof e.get===\'function\'&&typeof e.set===\'function\'){window.store=e;if(!window.$csSuccess){(function(){let c=null,i=0;function initC(){if(!c){c=document.createElement(\'div\');c.id=\'cs-notifications\';c.style.cssText=\'position:fixed;top:20px;right:20px;z-index:999999;display:flex;flex-direction:column;gap:8px;max-width:400px\';document.body.appendChild(c);if(!document.getElementById(\'cs-notification-styles\')){const s=document.createElement(\'style\');s.id=\'cs-notification-styles\';s.textContent=\'@keyframes csSlideInRight{from{transform:translateX(450px);opacity:0}to{transform:translateX(0);opacity:1}}@keyframes csSlideOutRight{from{transform:translateX(0);opacity:1}to{transform:translateX(450px);opacity:0}}@keyframes csProgressIndeterminate{0%{transform:translateX(-100%)}100%{transform:translateX(400%)}}\';document.head.appendChild(s);}}return c}function createNotification(msg,type,opts){opts=opts||{};const container=initC();const id=++i;const n=document.createElement(\'div\');n.dataset.id=id;const styles={success:{color:\'#4ec9b0\',icon:\'\\u2713\',borderColor:\'#4ec9b0\'},error:{color:\'#f48771\',icon:\'\\u2715\',borderColor:\'#f48771\'},warning:{color:\'#cca700\',icon:\'\\u26A0\',borderColor:\'#cca700\'},info:{color:\'#3794ff\',icon:\'\\u2139\',borderColor:\'#3794ff\'}};const st=styles[type]||styles.info;n.style.cssText=`background:#252526;border-left:3px solid ${st.borderColor};padding:12px 16px;border-radius:4px;box-shadow:0 2px 8px rgba(0,0,0,.25);display:flex;align-items:flex-start;gap:12px;animation:csSlideInRight .3s ease-out;min-width:350px`;const iconEl=document.createElement(\'div\');iconEl.style.cssText=`width:20px;height:20px;border-radius:50%;background:${st.color};color:#252526;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:bold;flex-shrink:0;margin-top:2px`;iconEl.textContent=st.icon;const content=document.createElement(\'div\');content.style.cssText=\'flex:1;display:flex;flex-direction:column;gap:8px\';const messageEl=document.createElement(\'div\');messageEl.style.cssText=\'color:#cccccc;font-size:13px;line-height:1.4;font-family:-apple-system,BlinkMacSystemFont,\"Segoe UI\",Roboto,sans-serif\';messageEl.textContent=msg;content.appendChild(messageEl);if(opts.loading){const progressBar=document.createElement(\'div\');progressBar.style.cssText=\'width:100%;height:2px;background:rgba(255,255,255,.1);border-radius:1px;overflow:hidden;margin-top:4px\';const progressFill=document.createElement(\'div\');progressFill.style.cssText=`height:100%;background:${st.color};width:100%;animation:csProgressIndeterminate 1.5s ease-in-out infinite`;progressBar.appendChild(progressFill);content.appendChild(progressBar)}const closeBtn=document.createElement(\'button\');closeBtn.textContent=\'\\u2715\';closeBtn.style.cssText=\'background:transparent;border:none;color:#ccc;font-size:16px;cursor:pointer;padding:4px;width:24px;height:24px;display:flex;align-items:center;justify-content:center;border-radius:4px\';closeBtn.onclick=()=>removeNotification(id);n.appendChild(iconEl);n.appendChild(content);n.appendChild(closeBtn);container.appendChild(n);if(!opts.loading){setTimeout(()=>removeNotification(id),opts.duration||5000)}return id}function removeNotification(id){if(!c)return;const n=c.querySelector(`[data-id=\"${id}\"]`);if(n){n.style.animation=\'csSlideOutRight .3s ease-in\';setTimeout(()=>{if(n.parentNode){n.parentNode.removeChild(n)}if(c.children.length===0&&c.parentNode){c.parentNode.removeChild(c);c=null}},300)}}window.$csSuccess=(msg,opts)=>createNotification(msg,\'success\',opts);window.$csError=(msg,opts)=>createNotification(msg,\'error\',opts);window.$csWarning=(msg,opts)=>createNotification(msg,\'warning\',opts);window.$csInfo=(msg,opts)=>createNotification(msg,\'info\',opts);window.$csLoading=(msg)=>createNotification(msg,\'info\',{loading:true});window.$csHideLoading=(id)=>removeNotification(id);})()}console.log(\'[CursorSeamless] init done, store bound\');}}catch(_e){console.warn(\'[CursorSeamless] i1 error:\',_e);}})(this);/*i1e*/'
_INJECT2_CODE = '/*i2s*//*wxv=' + INJECT_VERSION + '*/try{if(window.__csSeamlessRunning){throw \"__cs_dup\";}window.__csSeamlessRunning=true;var _lastAppliedToken=(window.store&&window.store.get(\"cursorAuth/accessToken\",-1))||\"\";var _lastNotifiedEmail=\"\";var _lastMachineIdsRev=-1;var _csMap=[];var _gSwitching=false,_gLastSuccess=0,_gConsecFail=0;var _gPostSwitchUntil=0;var _gBaseCooldown=30000,_gMaxCooldown=90000;var _gResetting=false;var _LIMIT_HINT_MSG=\"若换号成功但对话仍提示 limit：请先新开 Agent 对话；仍不行请在助手中「还原 Cursor」后再「获取账号并登录」。\";var _autoSwitchEnabled=false;var _origFetch=window.fetch;var _csPorts=[14520,14521,14522,14523,14524];var _csPort=14520;var _csNeedResolve=true;function _csUrl(p){return \"http://127.0.0.1:\"+_csPort+p;}async function _csResolveBase(){for(var _ci=0;_ci<_csPorts.length;_ci++){var _cp=_csPorts[_ci];try{var _cr=await _origFetch(\"http://127.0.0.1:\"+_cp+\"/api/ping\",{signal:AbortSignal.timeout(800)});if(_cr.ok){var _cd=await _cr.json();if(_cd&&_cd.service===\"wuxian-assistant\"){_csPort=_cp;_csNeedResolve=false;try{console.log(\"[CursorSeamless] resolved port:\",_cp);}catch(_){}return true;}}}catch(_ce){}}_csNeedResolve=true;return false;}function _switchCooldown(){if(_gConsecFail<=0)return _gBaseCooldown;return Math.min(_gBaseCooldown*Math.pow(2,_gConsecFail),_gMaxCooldown);}function _doSwitch(reason,extra){if(!_autoSwitchEnabled)return;if(_gSwitching)return;if(String(reason||\"\").indexOf(\"limit\")>=0&&Date.now()<_gPostSwitchUntil){try{console.log(\"[CursorSeamless] skip auto-switch (post-switch grace)\");}catch(_){}return;}var now=Date.now();if(now-_gLastSuccess<_switchCooldown())return;_gSwitching=true;console.log(\'[CursorSeamless] \'+reason+\', auto-switching... (fails:\'+_gConsecFail+\')\');var _lid;if(window.$csLoading){_lid=window.$csLoading(\'检测到账号额度用尽，正在自动切换账号（约需数秒，请勿手动操作）…\');}var _body={reason:String(reason||\"\")};try{if(extra&&typeof extra===\"object\"){if(extra.url)_body.url=String(extra.url).substring(0,300);if(extra.status)_body.status=extra.status;if(extra.snippet)_body.snippet=String(extra.snippet).substring(0,160);}}catch(_){}_origFetch(_csUrl(\'/api/auto-switch\'),{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify(_body),signal:AbortSignal.timeout(30000)}).then(function(r){return r.json()}).then(function(d){if(window.$csHideLoading&&_lid){window.$csHideLoading(_lid);}if(d.success){_gLastSuccess=Date.now();_gConsecFail=0;_gPostSwitchUntil=Date.now()+_POST_SWITCH_GRACE_MS;if(String(reason||\"\").indexOf(\"limit\")>=0){try{if(window.$csWarning){window.$csWarning(\"已自动换号。\"+_LIMIT_HINT_MSG,{duration:22000});}}catch(_lsh){}}}else if(d.expired){if(window.$csError){window.$csError(d.message||\"激活码已到期，请联系客服续费\",{duration:15000});}_gLastSuccess=Date.now()+120000;_gConsecFail=0;}else if(d.usage_gate){_gLastSuccess=Date.now();_gConsecFail=0;try{console.log(\"[CursorSeamless] usage gate skip: \"+(d.message||\"below threshold\"));}catch(_){}}else{_gConsecFail++;_gLastSuccess=Date.now();}_gSwitching=false;}).catch(function(e){if(window.$csHideLoading&&_lid){window.$csHideLoading(_lid);}_gConsecFail++;_gLastSuccess=Date.now();var _en=(e&&e.name)||\"Error\";var _em=(e&&e.message)||\"\";try{console.warn(\"[CursorSeamless] auto-switch fetch error:\",_en,_em);}catch(_){}if(_en!==\"TimeoutError\"&&_en!==\"AbortError\"){_csNeedResolve=true;}if(window.$csError){if(_en===\"TimeoutError\"){window.$csError(\"自动换号超时，服务器响应较慢，请稍后重试\",{duration:8000});}else if(_en!==\"AbortError\"){window.$csError(\"自动换号失败，请确保助手在后台运行 (\"+_en+\")\",{duration:10000});}}_gSwitching=false;});}var _lastNoLoginCheck=0;function _checkNoLogin(){if(!_autoSwitchEnabled)return;if(!window.store||_gSwitching)return;var t=window.store.get(\'cursorAuth/accessToken\',-1);if(t&&t!==\'\'&&t!==\'undefined\')return;var now=Date.now();if(now-_lastNoLoginCheck<5000)return;_lastNoLoginCheck=now;_lastAppliedToken=\"\";}setInterval(async()=>{try{if(!window.store)return;if(_csNeedResolve){try{await _csResolveBase();}catch(_re){}if(_csNeedResolve)return;}_checkNoLogin();var resp=await _origFetch(_csUrl(\'/api/get-token\'),{signal:AbortSignal.timeout(3000)});if(resp.ok){var data=await resp.json();if(!data.config){return;}_autoSwitchEnabled=!!data.config.auto_switch;if(!data.config.enabled){return;}if(data.machineIds&&data.machineIds.machineId){try{var _curMid=window.store.get(\'telemetry.machineId\',-1);if(data.machineIdsRev!==_lastMachineIdsRev||_curMid!==data.machineIds.machineId){_lastMachineIdsRev=data.machineIdsRev;if(data.machineIds.devDeviceId)window.store.set(\'telemetry.devDeviceId\',data.machineIds.devDeviceId,-1);window.store.set(\'telemetry.machineId\',data.machineIds.machineId,-1);if(data.machineIds.macMachineId)window.store.set(\'telemetry.macMachineId\',data.machineIds.macMachineId,-1);if(data.machineIds.sqmId)window.store.set(\'telemetry.sqmId\',data.machineIds.sqmId,-1);console.log(\"[CursorSeamless] machineIds aligned to store, rev=\"+data.machineIdsRev+\" mid=\"+data.machineIds.machineId);}}catch(_mie){}}if(Array.isArray(data.mappings)){_csMap=data.mappings;}if(!data.accessToken||data.accessToken===_lastAppliedToken){return;}_lastAppliedToken=data.accessToken;window.store.set(\'cursorAuth/accessToken\',data.accessToken,-1);if(data.refreshToken){window.store.set(\'cursorAuth/refreshToken\',data.refreshToken,-1);}if(data.email){window.store.set(\'cursorAuth/cachedEmail\',data.email,-1);}if(data.is_new&&data.machineIds){window.store.set(\'telemetry.devDeviceId\',data.machineIds.devDeviceId,-1);window.store.set(\'telemetry.machineId\',data.machineIds.machineId,-1);window.store.set(\'telemetry.macMachineId\',data.machineIds.macMachineId,-1);window.store.set(\'telemetry.sqmId\',data.machineIds.sqmId,-1);_origFetch(_csUrl(\"/api/ack-new\"),{method:\"POST\"}).catch(function(){});}if(data.email&&data.email!==_lastNotifiedEmail){_lastNotifiedEmail=data.email;if(window.$csSuccess){window.$csSuccess(\'账号已切换: \'+data.email);}}console.log(\'[CursorSeamless] Token applied:\',data.email);}}catch(e){if(e&&e.name===\"TypeError\"){_csNeedResolve=true;}if(e&&e.name!==\"AbortError\"&&e.name!==\"TypeError\"){console.warn(\'[CursorSeamless] Poll error:\',e);}}},1000);var _USAGE_POLL_MS=60000;setInterval(async()=>{try{if(!_autoSwitchEnabled)return;if(_gSwitching||_gResetting)return;if(Date.now()<_gPostSwitchUntil)return;if(_csNeedResolve)return;var r=await _origFetch(_csUrl(\"/api/check-usage\"),{method:\"POST\",headers:{\"Content-Type\":\"application/json\"},body:\"{}\",signal:AbortSignal.timeout(15000)});if(!r.ok)return;var d=await r.json();if(d&&d.should_switch){var _p=(typeof d.percent===\"number\")?d.percent.toFixed(0)+\"%\":(d.status||\"\");try{console.log(\"[CursorSeamless] usage poll -> switch (\"+_p+\")\");}catch(_){}_doSwitch(\"usage-poll \"+_p,{status:d.status,snippet:\"percent=\"+_p});}}catch(e){if(e&&e.name===\"TypeError\"){_csNeedResolve=true;}}},_USAGE_POLL_MS);var _RL_POLL_MS=2000;setInterval(async()=>{try{if(!_autoSwitchEnabled)return;if(_gSwitching||_gResetting)return;if(Date.now()<_gPostSwitchUntil)return;if(_csNeedResolve)return;var r=await _origFetch(_csUrl(\"/api/ratelimit-check\"),{method:\"POST\",headers:{\"Content-Type\":\"application/json\"},body:\"{}\",signal:AbortSignal.timeout(4000)});if(!r.ok)return;var d=await r.json();if(d&&d.should_switch){try{console.log(\"[CursorSeamless] ratelimit flag -> switch\");}catch(_){}_doSwitch(\"usage-poll rate_limited\",{status:\"rate_limited\",snippet:\"ratelimit-flag\"});}}catch(e){if(e&&e.name===\"TypeError\"){_csNeedResolve=true;}}},_RL_POLL_MS);var _POST_SWITCH_GRACE_MS=90000;function _csIsCursor(u){return !!u&&(u.indexOf(\"cursor.sh\")>=0||u.indexOf(\"cursor.com\")>=0||u.indexOf(\"cursor.so\")>=0);}function _csSR(s){if(typeof s!==\"string\"||!_csMap.length)return s;var out=s;for(var _i=0;_i<_csMap.length;_i++){var m=_csMap[_i];if(m&&typeof m.old===\"string\"&&typeof m.new===\"string\"&&out.indexOf(m.old)!==-1){out=out.split(m.old).join(m.new);}}return out;}function _csRewriteHeaders(h){try{if(!h)return h;if(typeof h.forEach===\"function\"&&typeof h.set===\"function\"){var ks=[];h.forEach(function(v,k){ks.push([k,v]);});for(var _j=0;_j<ks.length;_j++){var nv=_csSR(ks[_j][1]);if(nv!==ks[_j][1])h.set(ks[_j][0],nv);}return h;}if(Array.isArray(h)){for(var _a=0;_a<h.length;_a++){if(h[_a]&&typeof h[_a][1]===\"string\")h[_a][1]=_csSR(h[_a][1]);}return h;}if(typeof h===\"object\"){for(var _k in h){if(typeof h[_k]===\"string\")h[_k]=_csSR(h[_k]);}return h;}}catch(_){}return h;}window.fetch=async function(input,init){try{if(_csMap.length){var _u0=typeof input===\"string\"?input:(input&&typeof input.url===\"string\"?input.url:(input&&input.toString?input.toString():\"\"));if(_csIsCursor(_u0)){if(init&&init.headers){init.headers=_csRewriteHeaders(init.headers);}else if(input&&typeof input===\"object\"&&input.headers&&typeof input.headers.forEach===\"function\"){var _ch=false;var _nh=new Headers();input.headers.forEach(function(v,k){var nv=_csSR(v);if(nv!==v)_ch=true;_nh.set(k,nv);});if(_ch){try{input=new Request(input,{headers:_nh});}catch(_){}}}if(init&&typeof init.body===\"string\"){init.body=_csSR(init.body);}}}}catch(_ce){}var resp=await _origFetch.call(this,input,init);try{var url=typeof input===\'string\'?input:(input&&typeof input.url===\'string\'?input.url:(input&&input.toString?input.toString():\'\'));var _isCursor=url.indexOf(\'cursor.sh\')>=0||url.indexOf(\'cursor.com\')>=0||url.indexOf(\'cursor.so\')>=0;if(_isCursor&&(resp.status===401||resp.status===403||resp.status===429)){try{console.log(\'[CursorSeamless] HTTP \'+resp.status+\' \'+url+\' (audit only)\');}catch(_){}}}catch(_fe){}return resp;};setTimeout(function(){console.log(\"[CursorSeamless] Ready (API-only usage detection)\");},3000);}catch(_csErr){if(_csErr!==\"__cs_dup\"){console.error(\"[CursorSeamless] Init error:\",_csErr);}}/*i2e*/'
def _needs_privilege(path: str) -> bool:
    """检测文件或其所在目录是否需要提权才能写入"""
    parent = os.path.dirname(path)
    if os.access(parent, os.W_OK) and (not os.path.exists(path) or os.access(path, os.W_OK)):
            return False
    return True
def _win_needs_privilege(path: str) -> bool:
    """Windows 上判断是否需要 UAC 提权才能写入指定路径。\n\n    os.access 在 Windows 上对 ACL/UAC 不敏感（只看 read-only 位），经常误报\"可写\"。\n    这里实际尝试以 r+b 打开文件，捕获 PermissionError 来精确判断。\n    路径不存在时退化为父目录写探针。\n    """
    if platform.system()!= 'Windows':
        return False
    else:
        if not os.path.exists(path):
            parent = os.path.dirname(path)
            try:
                probe = os.path.join(parent, '.wxprobe_' + str(os.getpid()))
                with open(probe, 'w') as f:
                    f.write('ok')
                os.remove(probe)
            except OSError:
                return True
            else:
                return False
    try:
        with open(path, 'r+b'):
            pass
        return False
    except PermissionError:
        return True
    except OSError:
        return True
def _ps_quote(s: str) -> str:
    """PowerShell 单引号字符串转义：单引号 → 两个连续单引号"""
    return '\'' + (s or '').replace('\'', '\'\'') + '\''
def _win_privileged_actions(actions):
    """Windows: 在一次 UAC 弹窗内批量执行多个 copy 操作（避免给用户连弹两次）。\n\n    actions：形如 [(src, dst), (src2, dst2), ...] 的列表，按顺序执行 Copy-Item。\n    任一步失败即整体退出（$ErrorActionPreference=\'Stop\'）。\n\n    用户在 UAC 弹窗点\"否\" → 外层 PowerShell 抛出 NativeCommand 错误，\n    本函数统一抛 PermissionError，调用方据此向用户展示\"已取消授权\"。\n    """
    if not actions:
        return None
    else:
        import base64
        parts = ['$ErrorActionPreference=\'Stop\'']
        for src, dst in actions:
            parts.append('Copy-Item -LiteralPath ' + _ps_quote(src) + ' -Destination ' + _ps_quote(dst) + ' -Force')
        inner_ps = ';'.join(parts)
        inner_encoded = base64.b64encode(inner_ps.encode('utf-16le')).decode()
        outer_ps = '$ErrorActionPreference=\'Stop\';$p=Start-Process -FilePath \'powershell.exe\' -ArgumentList @(\'-NoProfile\',\'-WindowStyle\',\'Hidden\',\'-EncodedCommand\',' + _ps_quote(inner_encoded) + ') -Verb RunAs -Wait -PassThru;exit $p.ExitCode'
        outer_encoded = base64.b64encode(outer_ps.encode('utf-16le')).decode()
        try:
            result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-WindowStyle', 'Hidden', '-EncodedCommand', outer_encoded], capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise PermissionError('UAC 授权超时（180秒）')
        if result.returncode!= 0:
            stderr = (result.stderr or b'').decode('utf-8', errors='replace').strip()
            stdout = (result.stdout or b'').decode('utf-8', errors='replace').strip()
            msg = (stderr or stdout)[:240]
            lower = msg.lower()
            cancel_keywords = ('canceled', 'cancelled', 'elevation')
            cancel_zh = ('已取消', '由于用户', '拒绝', '操作已取消')
            if any((k in lower for k in cancel_keywords)) or any((k in msg for k in cancel_zh)):
                raise PermissionError('已取消 UAC 授权，请在弹窗中点击「是」后重试')
            else:
                raise PermissionError(f'UAC 提权写入失败: rc={result.returncode}, {msg}')
def _win_privileged_write(src: str, dst: str):
    """Windows UAC 提权单文件 copy（_win_privileged_actions 的语法糖）"""
    _win_privileged_actions([(src, dst)])
def _ensure_writable(path: str) -> tuple[bool, str]:
    """Linux 下若权限不足则通过 pkexec/sudo 提权。macOS 不走此函数。\n    返回 (success, error_message)。\n    """
    parent = os.path.dirname(path)
    if os.access(parent, os.W_OK) and (not os.path.exists(path) or os.access(path, os.W_OK)):
            return (True, '')
    system = platform.system()
    if system == 'Linux':
        uid = os.getuid()
        gid = os.getgid()
        esc_parent = parent.replace('\'', '\'\\\'\'')
        cmd = f'chown -R {uid}:{gid} \'{esc_parent}\''
        for elevator in ['pkexec', 'sudo']:
            if shutil.which(elevator):
                try:
                    subprocess.run([elevator, 'sh', '-c', cmd], check=True, capture_output=True, timeout=60)
                except subprocess.TimeoutExpired:
                    return (False, '授权超时，请重试')
                except subprocess.CalledProcessError:
                    pass
                except Exception as e:
                    return (False, f'权限处理异常: {e}')
                else:
                    return (True, '')
        return (False, '文件无写入权限，请用 sudo 运行本程序')
    else:
        if system == 'Darwin':
            return (True, '')
        else:
            if system == 'Windows':
                return (True, '')
            else:
                return (False, '文件无写入权限，请以管理员身份运行本程序')
def _mac_bak_path(js_path: str) -> str:
    """macOS 备份路径：存到 ~/.wuxian-assistant/ 避免 App Management 限制"""
    bak_dir = os.path.join(os.path.expanduser('~'), '.wuxian-assistant')
    os.makedirs(bak_dir, exist_ok=True)
    return os.path.join(bak_dir, 'workbench.desktop.main.js.bak')
def _mac_find_app_root(path: str) -> str:
    """从文件路径向上找到 .app 目录"""
    p = path
    while p and p!= '/':
        if p.endswith('.app'):
            return p
        p = os.path.dirname(p)
    return ''
def _mac_replace_file_in_app(src_file: str, target_path: str):
    """macOS: 将 src_file 原子替换到 target_path（必须在某个 .app Bundle 内）。\n\n    采用「整包副本 → 在副本里改 → 由内向外 ad-hoc 重签 → 原子替换」的策略，\n    绕过 macOS Sonoma/Sequoia 的 App Management TCC 拦截（即便 osascript 提权到\n    root，对 /Applications 内已识别 .app 的原地写仍会 EPERM）。\n\n    调用方需要保证 src_file 已经写好；本函数会通过 osascript 提权执行。\n    任何一步失败都会立即中断（&& 串联），失败时原 .app 保持不变，残留的\n    .wxtmp 目录会在下次调用时被清理。\n    """
    app_root = _mac_find_app_root(target_path)
    if not app_root:
        raise RuntimeError(f'未定位到 .app 根目录: {target_path}')
    else:
        rel = os.path.relpath(target_path, app_root)
        tmp_app = app_root + '.wxtmp'
        def esc(s: str) -> str:
            return s.replace('\'', '\'\\\'\'')
        e_app = esc(app_root)
        e_tmp = esc(tmp_app)
        e_src = esc(src_file)
        e_rel = esc(rel)
        e_fw = esc(os.path.join(tmp_app, 'Contents', 'Frameworks'))
        parts = [f'rm -rf \'{e_tmp}\'', f'cp -a \'{e_app}\' \'{e_tmp}\'', f'chflags -R nouchg \'{e_tmp}\'', f'chmod -R u+w \'{e_tmp}\'', f'xattr -cr \'{e_tmp}\'', f'cp -f \'{e_src}\' \'{e_tmp}/{e_rel}\'', f'(codesign --remove-signature \'{e_tmp}\' || true)', f'if [ -d \'{e_fw}\' ]; then find \'{e_fw}\' -name \'*.app\' -type d -print0 | xargs -0 -I HELPER codesign --force --timestamp=none --sign - \'HELPER\'; fi', f'codesign --force --timestamp=none --sign - \'{e_tmp}\'', f'rm -rf \'{e_app}\'', f'mv \'{e_tmp}\' \'{e_app}\'']
        cmd = ' && '.join(parts)
        script = f'do shell script \"{cmd}\" with administrator privileges'
        subprocess.run(['osascript', '-e', script], check=True, capture_output=True, timeout=300)
def _mac_privileged_write(src: str, dst: str):
    """macOS: 把 src 替换到 .app 内的 dst（副本修改 + 重签 + 原子替换）。"""
    _mac_replace_file_in_app(src, dst)
def _mac_inject_write(js_path: str, content: str, need_backup: bool):
    """macOS: 写入注入后的 JS 内容到 .app 内路径，走 App Management 安全路径。"""
    fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_inject_')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(content.encode('utf-8'))
        if need_backup:
            bak = _mac_bak_path(js_path)
            shutil.copy2(js_path, bak)
            print(f'[Injector] Backup created: {bak}')
        _mac_replace_file_in_app(tmp, js_path)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
def _mac_privilege_error_msg(stderr: str) -> str:
    """根据 osascript 的 stderr 生成用户友好的错误提示"""
    s = stderr.lower()
    if 'user canceled' in s or '-128' in s:
        return '您取消了授权，请重新操作并在弹出的密码框中输入密码'
    else:
        if 'not permitted' in s or 'operation not permitted' in s or 'permission denied' in s:
            if False:
                pass
            return 'macOS 系统拦截了写入操作（App 管理保护）。请按以下步骤操作：\n1. 打开「系统设置 → 隐私与安全性 → App 管理」\n2. 把「AI 助手」和「终端」加入列表并打开开关\n3. 完全退出 AI 助手后重新打开，再次尝试注入'
        else:
            if 'codesign' in s and ('failed' in s or 'error' in s or 'invalid' in s):
                return f'Cursor.app 重签名失败，可能导致启动黑屏。请执行：\n1. 彻底删除 Cursor.app：sudo rm -rf /Applications/Cursor.app\n2. 重新安装：brew reinstall --cask cursor（或官网重下 dmg）\n3. 先手动启动一次 Cursor 再来注入\n详细错误：{stderr[:300]}'
            else:
                if stderr:
                    return f'提权写入失败: {stderr}'
                else:
                    return '提权写入失败，请确保在弹出的密码框中输入密码'
def _clear_cache_safe():
    """清除 V8 字节码缓存，防止 Electron 加载旧编译缓存导致黑屏"""
    try:
        from core.cursor_process import clear_cursor_cache
        clear_cursor_cache()
    except Exception as e:
        print(f'[Injector] Cache clear failed: {e}')
class CursorInjector:
    """管理 Cursor 的 JS 注入（分基础档与完整档）：\n\n      基础档（无感换号，inject(pro=False)）：\n        - i0           完整性检查绕过\n        - i1s..i1e     暴露 window.store + 通知系统\n        - i2s..i2e     Token 轮询 + fetch 状态码监测 + 无感换号\n\n      完整档（完整代理，inject(pro=True)）：\n        - 基础档全部能力（i0 + i1 + i2）\n        - 域名替换     将 Cursor agent/API 域名替换为中继站域名\n        - 文本补丁     静态替换（token 上限 / 隐藏 upgrade toast / 抹付费提示）\n        - 正则补丁     isPure / tab completion / ext_verify 绕过\n\n      extensionHostProcess.js（基础档无感 + 完整档）：\n        - 指纹 hook     读 wx_eh_map.json，替换 Cursor API 请求里的旧 machineId（/*wxEhS*/）\n      extensionHostProcess.js（仅完整档）：\n        - 域名替换     将 Cursor agent/API 域名替换为中继站域名\n        - 正则补丁     ext_verify 绕过\n    """
    def __init__(self):
        self._js_path = _find_workbench_js()
        self._exthost_path = _find_exthost_js()
    @property
    def js_path(self) -> str | None:
        return self._js_path
    @property
    def exthost_path(self) -> str | None:
        return self._exthost_path
    def is_available(self) -> bool:
        return self._js_path is not None and os.path.isfile(self._js_path)
    def is_injected(self) -> bool:
        """基础注入检测：i0 + i1 + i2（无感换号）。
        完整注入时 is_injected() 同样为 True。"""
        if not self.is_available():
            return False
        try:
            return _file_contains_markers(
                self._js_path, (b'/*i0*/', b'/*i1s*/', b'/*i2s*/')
            )
        except Exception:
            return False
    def injected_version(self) -> str | None:
        """读取已注入代码里的版本标记 /*wxv=x.y.z*/；未注入或旧版无标记返回 None。"""
        if not self.is_available():
            return None
        else:
            try:
                with open(self._js_path, 'rb') as f:
                    raw = f.read()
                m = _INJECT_VERSION_RE.search(raw)
                return m.group(1).decode() if m else None
            except Exception:
                return None
    def is_stale(self) -> bool:
        """已注入但版本与当前 INJECT_VERSION 不一致（需重新注入才能用上最新逻辑）。\n        旧注入没有版本标记（injected_version() 返回 None）也算过期。"""
        if not self.is_injected():
            return False
        else:
            return self.injected_version()!= INJECT_VERSION
    def is_pro_injected(self) -> bool:
        """完整注入检测：Anthropic 补丁与完整性绕过标记。"""
        if not self.is_available():
            return False
        else:
            try:
                with open(self._js_path, 'rb') as f:
                    raw = f.read()
                return any((m in raw for m in _RELAY_MARKERS))
            except Exception:
                return False
    def is_exthost_fingerprint_injected(self) -> bool:
        if not self._exthost_path or not os.path.isfile(self._exthost_path):
            return False
        try:
            with open(self._exthost_path, 'rb') as f:
                return _EXTHOST_FP_MARKER in f.read()
        except Exception:
            return False
    def is_exthost_injected(self) -> bool:
        if not self._exthost_path or not os.path.isfile(self._exthost_path):
            return False
        else:
            try:
                with open(self._exthost_path, 'rb') as f:
                    raw = f.read()
                return any((m in raw for m in _RELAY_MARKERS))
            except Exception:
                return False
    def _backup(self):
        bak = self._js_path + '.bak'
        if not os.path.exists(bak):
            shutil.copy2(self._js_path, bak)
            print(f'[Injector] Backup created: {bak}')
    def inject(self, pro: bool=False) -> tuple[bool, str]:
        """注入 JS 代码。\n\n        pro=False: 仅注入 i0+i1+i2（无感换号）\n        pro=True:  注入全部（i0+i1+i2+i3 + 域名替换 + 正则补丁 + 文本补丁）\n\n        返回 (success, message)\n        """
        if not self.is_available():
            return (False, '未找到 Cursor 安装目录，请在「号池切号」页填写并保存 Cursor 安装路径')
        ok, err = _ensure_writable(self._js_path)
        if not ok:
            return (False, err)
        try:
            with open(self._js_path, 'rb') as f:
                raw = f.read()
            content = raw.decode('utf-8')
            print(f'[Injector] Read {len(raw)} bytes from {self._js_path}')
        except Exception as e:
            return (False, f'读取文件失败: {e}')
        crlf_count = content.count('\r\n')
        if crlf_count > 0:
            content = content.replace('\r\n', '\n')
            print(f'[Injector] Fixed {crlf_count} CRLF → LF (previous text-mode corruption)')
        content = self._strip_markers(content)
        if _INJECT0_SEARCH not in content:
            return (False, '未找到注入点 0 的匹配代码，Cursor 版本可能不兼容')
        content = content.replace(_INJECT0_SEARCH, _INJECT0_REPLACE, 1)
        if _INJECT1_SEARCH not in content:
            return (False, '未找到注入点 1 的匹配代码，Cursor 版本可能不兼容')
        content = content.replace(_INJECT1_SEARCH, _INJECT1_SEARCH + _INJECT1_CODE, 1)
        i1e_pos = content.find('/*i1e*/')
        if i1e_pos < 0:
            return (False, '注入点 1 插入异常')
        insert_pos = i1e_pos + len('/*i1e*/')
        content = content[:insert_pos] + _INJECT2_CODE + content[insert_pos:]
        content = _remove_between(content, '/*wxrs*/', '/*wxre*/')
        content, csum_result = _apply_checksum_patch(content)
        print(f'[Injector] checksum patch: {csum_result}')
        content, tips_results = _apply_product_tips_guard_patch(content)
        print(f"[Injector] product tips guard patch: {', '.join(tips_results)}")
        if pro:
            if _ANTHROPIC_PATCH_NEW in content:
                print('[Injector] anthropic patch: already applied')
            else:
                if _ANTHROPIC_PATCH_OLD in content:
                    content = content.replace(_ANTHROPIC_PATCH_OLD, _ANTHROPIC_PATCH_NEW, 1)
                    print('[Injector] anthropic patch: applied')
                else:
                    print('[Injector] anthropic patch: pattern not found (version mismatch?)')
            content, regex_results = _apply_regex_patches(content)
            print(f"[Injector] regex patches: {', '.join(regex_results)}")
            text_results = []
            for patch in _TEXT_PATCHES:
                if patch['search'] in content:
                    content = content.replace(patch['search'], patch['replace'])
                    text_results.append(patch['id'] + ':ok')
                else:
                    text_results.append(patch['id'] + ':miss')
            print(f"[Injector] text patches: {', '.join(text_results)}")
        is_mac_priv = platform.system() == 'Darwin' and _needs_privilege(self._js_path)
        is_win_priv = platform.system() == 'Windows' and _win_needs_privilege(self._js_path)
        if is_mac_priv:
            need_backup = not os.path.exists(_mac_bak_path(self._js_path))
        else:
            need_backup = not os.path.exists(self._js_path + '.bak')
        if is_mac_priv:
            try:
                _mac_inject_write(self._js_path, content, need_backup)
            except subprocess.CalledProcessError as e:
                stderr = (e.stderr or b'').decode(errors='replace').strip()
                print(f'[Injector] osascript failed: rc={e.returncode} stderr={stderr}')
                return (False, _mac_privilege_error_msg(stderr))
            except subprocess.TimeoutExpired:
                return (False, '授权超时，请重试')
            except Exception as e:
                return (False, f'写入文件失败: {e}')
        elif is_win_priv:
            tmp = ''
            try:
                fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_inject_')
                with os.fdopen(fd, 'wb') as f:
                    f.write(content.encode('utf-8'))
                bak_path = self._js_path + '.bak'
                actions = []
                if need_backup and (not os.path.exists(bak_path)):
                    actions.append((self._js_path, bak_path))
                actions.append((tmp, self._js_path))
                _win_privileged_actions(actions)
                print(f"[Injector] Wrote {len(content.encode('utf-8'))} bytes via UAC ({('with backup' if need_backup else 'no backup')})")
            except PermissionError as e:
                return (False, str(e))
            except Exception as e:
                return (False, f'写入文件失败: {e}')
            finally:
                try:
                    if tmp:
                        os.unlink(tmp)
                except Exception:
                    pass
        else:
            try:
                self._backup()
            except Exception as e:
                return (False, f'创建备份失败: {e}')
            try:
                out_bytes = content.encode('utf-8')
                with open(self._js_path, 'wb') as f:
                    f.write(out_bytes)
                print(f'[Injector] Wrote {len(out_bytes)} bytes (binary mode, LF only)')
            except Exception as e:
                return (False, f'写入文件失败: {e}')
        try:
            with open(self._js_path, 'rb') as f:
                verify = f.read()
            if verify == content.encode('utf-8'):
                print(f'[Injector] Write verification OK ({len(verify)} bytes)')
            else:
                print(f"[Injector] WARNING: Write verification MISMATCH! expected {len(content.encode('utf-8'))} got {len(verify)}")
        except Exception as e:
            print(f'[Injector] Write verification failed: {e}')
        try:
            from core.cursor_process import disable_cursor_auto_update
            if disable_cursor_auto_update():
                print('[Injector] Auto-update disabled')
        except Exception:
            pass
        _clear_cache_safe()
        eh_ok, eh_msg = self.inject_exthost_fingerprint()
        if eh_ok:
            print(f'[Injector] ExtHost fingerprint hook: {eh_msg}')
        else:
            print(f'[Injector] ExtHost fingerprint hook failed (non-fatal): {eh_msg}')
        if pro:
            print('[Injector] Pro injection complete (anthropic patch + integrity bypass)')
            return (True, 'JS 补丁已应用，重启 Cursor 后生效')
        else:
            print('[Injector] Basic injection complete (seamless switch only)')
            return (True, '注入成功（无感换号），重启 Cursor 后生效')
    def restore(self) -> tuple[bool, str]:
        """还原注入，优先使用 .bak 备份，否则移除 marker 代码"""
        if not self.is_available():
            return (False, '未找到 Cursor 安装目录')
        else:
            ok, err = _ensure_writable(self._js_path)
            if not ok:
                return (False, err)
            else:
                is_mac_priv = platform.system() == 'Darwin' and _needs_privilege(self._js_path)
                is_win_priv = platform.system() == 'Windows' and _win_needs_privilege(self._js_path)
                if is_mac_priv:
                    bak = _mac_bak_path(self._js_path)
                else:
                    bak = self._js_path + '.bak'
                if os.path.exists(bak):
                    try:
                        if is_mac_priv:
                            _mac_privileged_write(bak, self._js_path)
                        else:
                            if is_win_priv:
                                _win_privileged_write(bak, self._js_path)
                            else:
                                shutil.copy2(bak, self._js_path)
                        print('[Injector] Restored from backup')
                        _clear_cache_safe()
                    except PermissionError as e:
                        return (False, str(e))
                    except subprocess.CalledProcessError as e:
                        stderr = (e.stderr or b'').decode(errors='replace').strip()
                        return (False, _mac_privilege_error_msg(stderr))
                    except subprocess.TimeoutExpired:
                        return (False, '授权超时，请重试')
                    except Exception as e:
                        return (False, f'备份还原失败: {e}')
                    else:
                        return (True, '已从备份还原')
                else:
                    if not self.is_injected():
                        return (True, '当前未注入，无需还原')
                    else:
                        try:
                            with open(self._js_path, 'rb') as f:
                                content = f.read().decode('utf-8')
                            if '\r\n' in content:
                                content = content.replace('\r\n', '\n')
                            content = self._strip_markers(content)
                            if is_mac_priv:
                                fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_restore_')
                                try:
                                    with os.fdopen(fd, 'wb') as f:
                                        f.write(content.encode('utf-8'))
                                    _mac_privileged_write(tmp, self._js_path)
                                finally:
                                    try:
                                        os.unlink(tmp)
                                    except OSError:
                                        pass
                            else:
                                if is_win_priv:
                                    fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_restore_')
                                    try:
                                        with os.fdopen(fd, 'wb') as f:
                                            f.write(content.encode('utf-8'))
                                        _win_privileged_write(tmp, self._js_path)
                                    finally:
                                        try:
                                            os.unlink(tmp)
                                        except OSError:
                                            pass
                                else:
                                    with open(self._js_path, 'wb') as f:
                                        f.write(content.encode('utf-8'))
                            print('[Injector] Restored by stripping markers')
                            _clear_cache_safe()
                        except PermissionError as e:
                            return (False, str(e))
                        except subprocess.CalledProcessError as e:
                            stderr = (e.stderr or b'').decode(errors='replace').strip()
                            return (False, _mac_privilege_error_msg(stderr))
                        except Exception as e:
                            return (False, f'还原失败: {e}')
                        else:
                            return (True, '已还原')
    def inject_exthost_fingerprint(self) -> tuple[bool, str]:
        """在 extensionHostProcess.js 头部注入指纹 hook（读 wx_eh_map.json 替换请求里的 id）。"""
        if not self._exthost_path or not os.path.isfile(self._exthost_path):
            return (False, '未找到 extensionHostProcess.js')
        else:
            ok, err = _ensure_writable(self._exthost_path)
            if not ok:
                return (False, err)
            else:
                try:
                    with open(self._exthost_path, 'rb') as f:
                        content = f.read().decode('utf-8')
                except Exception as e:
                    return (False, f'读取 ExtHost 失败: {e}')
                if '\r\n' in content:
                    content = content.replace('\r\n', '\n')
                content = _remove_between(content, _EXTHOST_FP_START, _EXTHOST_FP_END)
                content = _build_exthost_fingerprint_hook() + content
                return self._write_exthost_content(content, 'ExtHost 指纹 hook 已应用')
    def _write_exthost_content(self, content: str, success_msg: str) -> tuple[bool, str]:
        """写入 extensionHostProcess.js（含备份 / 提权逻辑）。"""
        if not self._exthost_path:
            return (False, 'ExtHost 路径未知')
        is_mac_priv = platform.system() == 'Darwin' and _needs_privilege(self._exthost_path)
        is_win_priv = platform.system() == 'Windows' and _win_needs_privilege(self._exthost_path)
        if is_mac_priv:
            bak_dir = os.path.join(os.path.expanduser('~'), '.wuxian-assistant')
            os.makedirs(bak_dir, exist_ok=True)
            bak = os.path.join(bak_dir, 'extensionHostProcess.js.bak')
        else:
            bak = self._exthost_path + '.bak'
        if not is_win_priv:
            try:
                if not os.path.exists(bak):
                    shutil.copy2(self._exthost_path, bak)
                    print(f'[Injector] ExtHost backup created: {bak}')
            except Exception as e:
                return (False, f'创建 ExtHost 备份失败: {e}')
        if is_mac_priv:
            fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_exthost_')
            try:
                with os.fdopen(fd, 'wb') as f:
                    f.write(content.encode('utf-8'))
                _mac_privileged_write(tmp, self._exthost_path)
            except subprocess.CalledProcessError as e:
                stderr = (e.stderr or b'').decode(errors='replace').strip()
                return (False, _mac_privilege_error_msg(stderr))
            except subprocess.TimeoutExpired:
                return (False, '授权超时，请重试')
            finally:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        elif is_win_priv:
            tmp = ''
            try:
                fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_exthost_')
                with os.fdopen(fd, 'wb') as f:
                    f.write(content.encode('utf-8'))
                actions = []
                if not os.path.exists(bak):
                    actions.append((self._exthost_path, bak))
                actions.append((tmp, self._exthost_path))
                _win_privileged_actions(actions)
                print(f"[Injector] ExtHost wrote {len(content.encode('utf-8'))} bytes via UAC")
            except PermissionError as e:
                return (False, str(e))
            except Exception as e:
                return (False, f'写入 ExtHost 失败: {e}')
            finally:
                try:
                    if tmp:
                        os.unlink(tmp)
                except Exception:
                    pass
        else:
            try:
                with open(self._exthost_path, 'wb') as f:
                    f.write(content.encode('utf-8'))
            except Exception as e:
                return (False, f'写入 ExtHost 失败: {e}')
        return (True, success_msg)
    def inject_exthost(self) -> tuple[bool, str]:
        """在 extensionHostProcess.js 中替换 API 域名 + 应用正则补丁。"""
        if not self._exthost_path or not os.path.isfile(self._exthost_path):
            return (False, '未找到 extensionHostProcess.js')
        else:
            ok, err = _ensure_writable(self._exthost_path)
            if not ok:
                return (False, err)
            else:
                try:
                    with open(self._exthost_path, 'rb') as f:
                        content = f.read().decode('utf-8')
                except Exception as e:
                    return (False, f'读取 ExtHost 失败: {e}')
                if '\r\n' in content:
                    content = content.replace('\r\n', '\n')
                    print('[Injector] Fixed CRLF contamination in ExtHost JS')
                content = _remove_between(content, '/*wxs*/', '/*wxe*/')
                content, regex_results = _apply_regex_patches(content)
                print(f"[Injector] ExtHost regex patches: {', '.join(regex_results)}")
                return self._write_exthost_content(content, 'ExtHost 完整性绕过补丁已应用')
    def restore_exthost(self) -> tuple[bool, str]:
        """从备份或通过 marker 移除来还原 ExtHost。"""
        try:
            from core.machine_reset import clear_token_file
            clear_token_file()
        except Exception:
            pass
        if not self._exthost_path or not os.path.isfile(self._exthost_path):
            return (True, 'ExtHost 文件不存在，跳过')
        else:
            ok, err = _ensure_writable(self._exthost_path)
            if not ok:
                return (False, err)
            else:
                is_mac_priv = platform.system() == 'Darwin' and _needs_privilege(self._exthost_path)
                is_win_priv = platform.system() == 'Windows' and _win_needs_privilege(self._exthost_path)
                if is_mac_priv:
                    bak_dir = os.path.join(os.path.expanduser('~'), '.wuxian-assistant')
                    bak = os.path.join(bak_dir, 'extensionHostProcess.js.bak')
                else:
                    bak = self._exthost_path + '.bak'
                if os.path.exists(bak):
                    try:
                        if is_mac_priv:
                            _mac_privileged_write(bak, self._exthost_path)
                        else:
                            if is_win_priv:
                                _win_privileged_write(bak, self._exthost_path)
                            else:
                                shutil.copy2(bak, self._exthost_path)
                    except PermissionError as e:
                        return (False, str(e))
                    except subprocess.CalledProcessError as e:
                        stderr = (e.stderr or b'').decode(errors='replace').strip()
                        return (False, _mac_privilege_error_msg(stderr))
                    except Exception as e:
                        return (False, f'ExtHost 还原失败: {e}')
                    else:
                        return (True, 'ExtHost 已从备份还原')
                else:
                    if not self.is_exthost_injected() and (not self.is_exthost_fingerprint_injected()):
                            return (True, 'ExtHost 未注入，无需还原')
                    try:
                        with open(self._exthost_path, 'rb') as f:
                            content = f.read().decode('utf-8')
                        if '\r\n' in content:
                            content = content.replace('\r\n', '\n')
                        content = _remove_between(content, _EXTHOST_FP_START, _EXTHOST_FP_END)
                        content = _remove_between(content, '/*wxs*/', '/*wxe*/')
                        if is_mac_priv:
                            fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_exthost_restore_')
                            try:
                                with os.fdopen(fd, 'wb') as f:
                                    f.write(content.encode('utf-8'))
                                _mac_privileged_write(tmp, self._exthost_path)
                            finally:
                                try:
                                    os.unlink(tmp)
                                except OSError:
                                    pass
                        else:
                            if is_win_priv:
                                fd, tmp = tempfile.mkstemp(suffix='.js', prefix='cursor_exthost_restore_')
                                try:
                                    with os.fdopen(fd, 'wb') as f:
                                        f.write(content.encode('utf-8'))
                                    _win_privileged_write(tmp, self._exthost_path)
                                finally:
                                    try:
                                        os.unlink(tmp)
                                    except OSError:
                                        pass
                            else:
                                with open(self._exthost_path, 'wb') as f:
                                    f.write(content.encode('utf-8'))
                    except PermissionError as e:
                        return (False, str(e))
                    except subprocess.CalledProcessError as e:
                        stderr = (e.stderr or b'').decode(errors='replace').strip()
                        return (False, _mac_privilege_error_msg(stderr))
                    except Exception as e:
                        return (False, f'ExtHost 还原失败: {e}')
                    else:
                        return (True, 'ExtHost 已通过标记移除还原')
    @staticmethod
    def _strip_markers(content: str) -> str:
        """移除所有注入标记和其间代码。\n\n        文本补丁（_TEXT_PATCHES）和 H2 正则补丁的完整反向还原依赖 .bak\n        备份文件，此函数只处理标记式代码块。\n        """
        content = content.replace(_INJECT0_REPLACE, _INJECT0_SEARCH)
        _OLD_I0_REPLACE = '_showNotification(){/*i0*/}_showNotificationOld(){'
        content = content.replace(_OLD_I0_REPLACE, _INJECT0_SEARCH)
        if _ANTHROPIC_PATCH_NEW in content:
            content = content.replace(_ANTHROPIC_PATCH_NEW, _ANTHROPIC_PATCH_OLD)
        content = content.replace(_PRODUCT_TIPS_P6E_NEW, _PRODUCT_TIPS_P6E_OLD)
        content = content.replace(_PRODUCT_TIPS_U6E_NEW, _PRODUCT_TIPS_U6E_OLD)
        content = content.replace(_PRODUCT_TIPS_F6E_NEW, _PRODUCT_TIPS_F6E_OLD)
        content = content.replace(_PRODUCT_TIPS_G6E_NEW, _PRODUCT_TIPS_G6E_OLD)
        content = _remove_between(content, '/*wxFetchIntercept*/', '/*wxFetchInterceptEnd*/')
        content = _remove_between(content, '/*wxrs*/', '/*wxre*/')
        content = _remove_between(content, '/*i1s*/', '/*i1e*/')
        content = _remove_between(content, '/*i2s*/', '/*i2e*/')
        content = _remove_between(content, '/*i3s*/', '/*i3e*/')
        content = _CSUM_REVERSE.sub(_reverse_csum, content)
        for patch in _TEXT_PATCHES:
            rep = patch['replace']
            if not rep or len(rep) < 8:
                continue
            else:
                if rep in content:
                    if patch['search'] not in content:
                        content = content.replace(rep, patch['search'])
        return content
def _remove_between(text: str, start_marker: str, end_marker: str) -> str:
    """移除从 start_marker 到 end_marker（含标记本身）的内容"""
    s = text.find(start_marker)
    if s < 0:
        return text
    else:
        e = text.find(end_marker, s)
        if e < 0:
            return text
        else:
            return text[:s] + text[e + len(end_marker):]

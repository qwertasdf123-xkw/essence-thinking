"""Choose a small set of skills for one decision. No LLM or external writes."""
import argparse
import json
from pathlib import Path

# Capability names are stable IDs. There is no predecessor or successor column.
NEEDS = {
    "facts": ("Explore", "回读能改变判断的一条原始依据"),
    "boundary": ("Strip", "区分目标、硬约束、候选方法与排除项"),
    "alternative": ("Stack", "选一个能改变判断的差异：拆出可独立核验的陈述，或改变一个条件，给出不同预测"),
    "pattern": ("Extract", "只提炼经实例支持的关系，标明例外"),
    "design": ("Network", "组合最小可执行方案，写出回退条件"),
    "check": ("Consolidate", "对照预期、实际结果、独立证据及反例"),
    "retain": ("Evolve", "只保存待验证经验、边界与反例，不自动晋升"),
}
ROLES = {
    "scope": {"read","filter","audit"},
    "source": {"read","extract","index","audit"},
    "reference": {"read","compare","audit"},
    "constraint": {"read","validate","audit"},
    "test": {"read","validate","audit"},
    "unknown": {"read"},
}
def require(condition, message):
    if not condition:
        raise ValueError(message)

def valid_text(v):
    return isinstance(v,str) and bool(v.strip()) and len(v)<=500

def update(previous, delta):
    """Merge only stated changes. Roles keyed by artifact ID survive compression."""
    require(isinstance(delta,dict) and set(delta)<=set("needs materials ideas probe practice inquiry recheck".split()),"unknown cognition field")
    state={**previous,**delta}
    # One-shot instruction, not a flag that can retrigger on every restore.
    recheck=state.pop("recheck",False)
    require(type(recheck) is bool,"recheck must be boolean")
    for key in ("needs","ideas"):
        seq=state.get(key,[])
        require(isinstance(seq,list) and all(valid_text(x) for x in seq),key+" must be a list of strings")
        require(key!="needs" or set(seq)<=NEEDS.keys(),"unknown need")
        state[key]=list(dict.fromkeys(seq))
    issues=[]
    if state.get("practice","off") not in ("off","ops","dev"):
        issues.append("practice 仅限 off/ops/dev，无练习需求请省略")
    if isinstance(delta.get("materials"),dict):
        for name,item in delta["materials"].items():
            if not isinstance(item,dict):
                issues.append("materials 每项使用 role 和 use")
                break
            role=item.get("role","unknown")
            if not isinstance(role,str) or role not in ROLES:
                issues.append("role 仅限 scope/source/reference/constraint/test/unknown")
                break
    require(not issues,"。".join(issues)+"。示例 scope/filter，source/extract 需 basis，reference/compare。保持原边界，不确定时 unknown/read。")
    probe=state.get('probe')
    if probe is not None:
        require(isinstance(probe,dict) and set(probe)=={'sample','accept','reject'} and all(valid_text(x) for x in probe.values()),"probe needs sample, accept, reject")
    inquiry=state.get("inquiry")
    if inquiry is not None:
        require(isinstance(inquiry,dict) and set(inquiry)=={"question","source","revision","yes","no","required","checked"},
                "inquiry needs question/source/revision/yes/no/required/checked")
        require(all(valid_text(inquiry[k]) for k in ("question","source","revision","yes","no"))
                and all(type(inquiry[k]) is bool for k in ("required","checked")), "invalid inquiry")
    materials=delta.get("materials",{})
    require(isinstance(materials,dict),"materials must be keyed by ID")
    merged=dict(previous.get("materials",{}))
    for k,v in materials.items():
        require(valid_text(k) and isinstance(v,dict) and set(v)<=set("role use basis".split()),"invalid artifact")
        role=v.get("role","unknown")
        use=v.get("use")
        require(isinstance(role,str) and role in ROLES and valid_text(use),"invalid role or use")
        old=merged.get(k)
        if role=="source" and (use in ("extract","index") or (old and old["role"]!="source")):
            require(valid_text(v.get("basis")),"source needs an explicit basis for extraction, indexing or role expansion")
        if "basis" in v:require(valid_text(v["basis"]),"basis must be text")
        merged[k]=dict(v,role=role)
    state["materials"]=merged
    # A past lookup suppresses a repeated attempt, never a different decision.
    old=previous.get("inquiry")
    if inquiry and old and old["checked"]:
        source=inquiry["source"]
        same_lookup=all(old[k]==inquiry[k] for k in ("question","source","revision"))
        same_decision=(old["required"]==inquiry["required"] and
                       all(old[k].strip()==inquiry[k].strip() for k in ("yes","no")))
        same_use=previous.get("materials",{}).get(source)==merged.get(source)
        if same_lookup:
            state["inquiry"]=dict(inquiry,checked=same_decision and same_use)
    if recheck:
        require(inquiry is not None,"recheck needs an inquiry")
        state["inquiry"]=dict(inquiry,required=True,checked=False)
        if "facts" not in state["needs"]:
            state["needs"].append("facts")
    return state

def effective_needs(s):
    needs=set(s.get('needs',[]))
    q=s.get('inquiry')
    if q and not q['required'] and (q['yes'].strip()==q['no'].strip() or s.get('probe') or q['checked']):
        needs.discard('facts')
    return needs

def choose(state, *, passed=False, failed=False, drift=False, stalled=False):
    """Use current evidence. An eligible set is unordered. Stop ends this decision only."""
    s=update({},state)
    blocked=[]
    for key,m in s['materials'].items():
        if m['use'] not in ROLES[m['role']]:
            blocked.append(key)
    needs=effective_needs(s)
    probe=s.get('probe')
    ideas=s['ideas']
    practice={"ops":"预判故障层，亲手执行一项只读检查，对照预期与真实输出。",
              "dev":"先预测边界行为，亲手改动一个函数或反例测试，再核对结果。"}
    def result(mode,selected,reason,park=None):
        selected=set(selected)
        return dict(mode=mode,active={NEEDS[n][0]:NEEDS[n][1] for n in sorted(selected)},
                    reason=reason,blockedMaterials=blocked,parked=ideas if park is None else park,
                    deferred=sorted(needs-selected),practice=practice.get(s.get('practice')))
    if blocked:
        return result("hold",{"boundary","check"},"暂停所列材料的越界用途。确认角色或缩小动作，其他独立工作可继续。")
    if drift:
        return result("reopen",{"facts","check"},"依据、约定或引用变化，回读受影响原文并复验。")
    if failed:
        if stalled:
            return result('pause',set(),"同一反例没有新证据。停止重复试错，指出缺少的决定性观察。")
        return result("reopen",{"boundary","alternative","check"},"保留失败样本，找一个与原解释预测不同的反例再测。")
    q=s.get('inquiry')
    if q and 'facts' in needs:
        if q['checked']:
            return result('pause',set(),'该版本已查，必需依据仍缺失。复用记录或换一个未查来源，不重复读取。')
        elif 'boundary' not in needs:
            return result('clarify',{'facts'},'仅查 '+q['source']+' 以回答 '+q['question']+'。记录观察后重新选择。')
    if "boundary" in needs or "facts" in needs:
        return result("clarify",needs & {"boundary","facts"},"只补足影响当前行动的前提。")
    if passed:
        if 'retain' in needs:
            return result("candidate",{"retain"},"已有验收依据，按独立门禁登记候选后结束。")
        return result('stop',set(),"当前验收已满足。新方法只有改变验收或暴露反例才重开。")
    if stalled:
        return result("pause",set(),"没有新观察。暂停推演，说明哪条证据会改变决定。")
    if probe:
        r=result("test",{"check"},"已有能区分方案的实验。冻结新增分支，先运行样本及反例。")
        r['probe']=probe
        return r
    # Park optional alternatives for this decision only; retain independent needs.
    if q and not q['required'] and q['yes'].strip()==q['no'].strip():
        needs.discard('alternative')
        if not needs:
            return result("work",{"check"},"两种答案不改变当前行动。保留分歧，核验共同结果，不扩展条件。")
        return result("work",[n for n in ("check","pattern","design") if n in needs],
                      "两种答案不改变当前行动，暂存备选，继续独立工作。")
    if len(ideas)>=2:
        r=result("compare",{"alternative","check"},"先比较两项在同一输入上的不同预测。其他想法留存，不重启整轮讨论。",ideas[2:])
        r["compare"]=ideas[:2]
        return r
    if "retain" in needs:
        needs.remove("retain")
        needs.add("check")

    if not needs:
        needs={"check"} if ideas or q else {"design"}
    # Pick complementary outputs. Move excess work to the next decision.
    selected=[n for n in ("check","alternative","pattern","design") if n in needs][:3]
    return result("work",selected,"仅产出当前缺口所需的结果。出现新证据再选择，不按列表顺序执行。")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state",type=Path,required=True)
    args=parser.parse_args()
    try:
        data=json.loads(args.state.read_text('utf-8-sig'))
        print(json.dumps(choose(data),ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError) as exc:
        parser.error(str(exc))
if __name__=='__main__':
    main()

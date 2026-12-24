<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { trialRouting, type TrialResult, type TicketPriority, createAutomationRule, deleteAutomationRule, getAutomationRules, updateAutomationRule, type AutomationRule, type AutomationRuleWrite } from '../api/automation'
import { getCategories, type CategoryRead } from '../api/category'
const rules=ref<AutomationRule[]>([]), categories=ref<CategoryRead[]>([]), loading=ref(false), saving=ref(false), error=ref(''), notice=ref(''), editId=ref<number|null>(null)
const blank=():AutomationRuleWrite=>({name:'',description:'',conditions:{},action_type:'NOTIFY_ADMIN',action_value:null,priority:100,is_enabled:true})
const form=reactive<AutomationRuleWrite>(blank())
const actionLabels={SET_PRIORITY:'提升工单优先级',NOTIFY_ADMIN:'通知管理员'}
const priorityLabels={LOW:'低',NORMAL:'普通',HIGH:'高'}
const strategies={SUGGEST:'仅建议',CLASSIFY:'自动分类',AUTO:'自动分类并分派'}
const sample=reactive({title:'',description:'',priority:'NORMAL' as TicketPriority,category_id:0})
const result=ref<TrialResult>()
const checking=ref(false)
let version=0
watch([form,sample],()=>{version++;result.value=undefined})
function changeAction(){
  form.action_value=null
  delete form.conditions.strategy
}
async function trial(){
  const current=version
  checking.value=true
  error.value=''
  try{
    const response=await trialRouting({...sample,conditions:{...form.conditions}})
    if(current===version) result.value=response.data
  }catch(e){error.value=e instanceof Error?e.message:'试算失败'}
  finally{checking.value=false}
}
async function load(){loading.value=true;error.value='';try{const [r,c]=await Promise.all([getAutomationRules(),getCategories()]);rules.value=r.data;categories.value=c.data}catch(e){error.value=e instanceof Error?e.message:'加载失败'}finally{loading.value=false}}
function reset(){editId.value=null;Object.assign(form,blank())}
function edit(rule:AutomationRule){editId.value=rule.id;Object.assign(form,{name:rule.name,description:rule.description??'',conditions:{...rule.conditions},action_type:rule.action_type,action_value:rule.action_value,priority:rule.priority,is_enabled:rule.is_enabled})}
async function save(){
if(saving.value)return
const strategy=form.conditions.strategy
if(strategy && form.is_enabled && strategy!=='SUGGEST' && !window.confirm('启用后将对符合条件的新工单执行「'+strategies[strategy]+'」，无需逐单确认。确定保存？'))return
saving.value=true;error.value='';notice.value='';try{const data={...form,name:form.name.trim(),description:form.description?.trim()||null,conditions:{...form.conditions}};if(editId.value)await updateAutomationRule(editId.value,data);else await createAutomationRule(data);notice.value='规则已保存';reset();await load()}catch(e){error.value=e instanceof Error?e.message:'保存失败'}finally{saving.value=false}}
async function remove(rule:AutomationRule){if(!window.confirm(`确定删除规则「${rule.name}」吗？`))return;try{await deleteAutomationRule(rule.id);notice.value='规则已删除';await load()}catch(e){error.value=e instanceof Error?e.message:'删除失败'}}
onMounted(()=>{void load()})
</script>
<template>
<section class="page-container automation-page"><header class="page-heading"><div><p class="eyebrow">WORKFLOW AUTOMATION</p><h1>工单自动化规则</h1><p class="muted">根据新工单的条件自动执行动作，减少重复操作。</p></div><button class="button button-secondary" @click="load">刷新</button></header>
<div v-if="notice" class="alert alert-success">{{notice}}</div><div v-if="error" class="alert alert-error">{{error}}</div>
<div class="automation-grid"><section class="panel automation-editor"><div class="panel-heading"><div><h2>{{editId?'编辑规则':'创建规则'}}</h2><p class="muted">当前支持新工单创建时触发。</p></div></div>
<form class="automation-form" @submit.prevent="save"><label>规则名称<input v-model="form.name" required maxlength="120" placeholder="例如：高优先级工单提醒" /></label><label>规则说明<input v-model="form.description" maxlength="300" placeholder="可选，说明规则用途" /></label>
<div class="form-section"><strong>触发条件</strong><label>工单优先级<select v-model="form.conditions.priority"><option :value="undefined">不限</option><option value="LOW">低</option><option value="NORMAL">普通</option><option value="HIGH">高</option></select></label><label>工单分类<select v-model.number="form.conditions.category_id"><option :value="undefined">全部分类</option><option v-for="c in categories" :key="c.id" :value="c.id">{{c.name}}</option></select></label></div>
<div class="form-section"><strong>执行动作</strong><label>动作<select v-model="form.action_type" @change="changeAction"><option value="NOTIFY_ADMIN">通知管理员</option><option value="SET_PRIORITY">提升工单优先级</option></select></label><label v-if="form.action_type==='SET_PRIORITY'">目标优先级<select v-model="form.action_value" required><option value="NORMAL">普通</option><option value="HIGH">高</option></select></label></div>
<section class="smart" v-if="form.action_type==='NOTIFY_ADMIN'">
<label>智能分流策略<select v-model="form.conditions.strategy">
<option :value="undefined">关闭智能分流，仅通知</option>
<option v-for="(name,key) in strategies" :key="key" :value="key">{{name}}</option>
</select></label>
<template v-if="form.conditions.strategy">
<p>本地分析，不调用模型。高风险或分类不明确时转人工。多条智能规则匹配时只执行最先匹配的一条。</p>
<strong>试算当前规则</strong>
<input v-model="sample.title" maxlength="200" placeholder="测试标题，例如 VPN 连接超时" aria-label="测试标题">
<textarea v-model="sample.description" maxlength="5000" rows="2" placeholder="问题描述（可选）" aria-label="测试描述"></textarea>
<select v-model.number="sample.category_id" aria-label="测试分类"><option :value="0">选择原分类</option><option v-for="c in categories" :key="c.id" :value="c.id">{{c.name}}</option></select>
<select v-model="sample.priority" aria-label="测试优先级"><option v-for="(name,key) in priorityLabels" :key="key" :value="key">{{name}}优先级</option></select>
<button class="button button-secondary" type="button" :disabled="checking || !sample.title.trim() || !sample.category_id" @click="trial">试算，不写入工单</button>
<div v-if="result" role="status" :class="{risk:result.risk}">
<strong>{{result.matched?result.reason:'未命中当前规则条件'}}</strong>
<p v-if="result.category">建议分类 · {{result.category}}</p>
<p v-if="result.candidate">{{result.candidate.name}} · 在办 {{result.candidate.active}} 单 · 同类已解决 {{result.candidate.similar}} 单</p>
</div>
</template></section>
<label>执行顺序（数字越小越先执行）<input v-model.number="form.priority" type="number" min="1" max="1000" required /></label><label class="switch-row"><input v-model="form.is_enabled" type="checkbox" />启用规则</label><div class="form-actions"><button class="button button-primary" :disabled="saving">{{saving?'保存中…':'保存规则'}}</button><button v-if="editId" type="button" class="button button-secondary" @click="reset">取消编辑</button></div></form></section>
<section class="panel automation-list"><div class="panel-heading"><div><h2>规则列表</h2><p class="muted">{{rules.length}} 条规则 · 仅管理员可管理</p></div><span class="count-pill">{{rules.filter(r=>r.is_enabled).length}} 条启用</span></div><div v-if="loading" class="empty-state">正在加载规则…</div><div v-else-if="!rules.length" class="empty-state">暂无自动化规则，创建第一条规则吧。</div><article v-for="r in rules" :key="r.id" class="rule-card"><div class="rule-top"><div><strong>{{r.name}}</strong><span class="status-pill" :class="r.is_enabled?'is-enabled':'is-disabled'">{{r.is_enabled?'已启用':'已停用'}}</span></div><small>优先级 {{r.priority}}</small></div><p class="muted">{{r.description||'暂无说明'}}</p><div class="rule-summary"><span>条件：{{r.conditions.priority?priorityLabels[r.conditions.priority]+'优先级':'所有优先级'}}{{r.conditions.category_id?' · 指定分类':''}}</span><span>动作：{{actionLabels[r.action_type]}}{{r.conditions.strategy?' · '+strategies[r.conditions.strategy]:''}}{{r.action_value?' → '+priorityLabels[r.action_value]+'优先级':''}}</span></div><div class="rule-actions"><button class="button button-secondary" @click="edit(r)">编辑</button><button class="button button-danger" @click="remove(r)">删除</button></div></article></section></div>
</section>
</template>
<style scoped>
.smart{display:grid;gap:12px;min-width:0;padding:16px;background:#f3f7ff;border:1px solid #d9e6ff;border-radius:12px;color:#21416f;font-size:14px}
.smart p{margin:0;font-size:13px;line-height:1.7;color:#526682}
.smart textarea,.smart select,.smart input{font:inherit;width:100%;min-width:0;box-sizing:border-box;padding:10px;border:1px solid #cddbf4;background:white;border-radius:9px}
.smart [role=status]{background:white;padding:12px;border-radius:10px;overflow-wrap:anywhere}
.smart .risk{color:#a8471e}

.automation-page{display:flex;flex-direction:column;gap:20px}.page-heading{display:flex;align-items:center;justify-content:space-between;gap:16px}.page-heading h1{margin:4px 0 6px}.eyebrow{font-size:11px;letter-spacing:.12em;color:#4778df;font-weight:800}.muted{color:#8293ad;font-size:13px}.automation-grid{display:grid;grid-template-columns:minmax(300px,.85fr) minmax(400px,1.15fr);gap:18px;align-items:start}.panel{background:#fff;border:1px solid #dfe7f2;border-radius:16px;padding:22px;box-shadow:0 8px 24px rgba(24,47,83,.035)}.panel-heading{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px}.panel-heading h2{margin:0;font-size:17px}.panel-heading p{margin:6px 0 0}.automation-form{display:flex;flex-direction:column;gap:14px}.automation-form label{display:flex;flex-direction:column;gap:7px;font-size:13px;color:#425574;font-weight:650}.automation-form input:not([type=checkbox]),.automation-form select{width:100%;height:42px;padding:0 12px;border:1px solid #d8e2ef;border-radius:9px;background:#fff;color:#20314c;font:inherit}.form-section{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:14px;border-radius:12px;background:#f7f9fc}.form-section strong{grid-column:1/-1;font-size:13px}.switch-row{flex-direction:row!important;align-items:center}.form-actions,.rule-actions{display:flex;gap:9px}.button{border:0;border-radius:9px;padding:10px 15px;font-weight:700;cursor:pointer}.button:disabled{opacity:.6}.button-primary{background:#2864e8;color:white}.button-secondary{background:#f0f4fa;color:#35506f}.button-danger{background:#fff0f0;color:#d34b53}.count-pill,.status-pill{border-radius:999px;padding:5px 9px;font-size:11px;background:#edf4ff;color:#3268d9}.rule-card{padding:16px 0;border-top:1px solid #edf1f6}.rule-top{display:flex;justify-content:space-between;gap:12px;align-items:center}.rule-top>div{display:flex;align-items:center;gap:9px}.rule-top small{color:#8293ad}.is-enabled{background:#e9faf2;color:#13865a}.is-disabled{background:#f0f2f5;color:#718096}.rule-summary{display:flex;flex-direction:column;gap:6px;padding:11px 12px;border-radius:9px;background:#f7f9fc;color:#586b87;font-size:12px}.rule-actions{justify-content:flex-end;margin-top:12px}.empty-state{padding:36px 12px;text-align:center;color:#8796ad;font-size:13px}.alert{padding:12px 14px;border-radius:9px;font-size:13px}.alert-success{background:#effbf5;color:#13865a}.alert-error{background:#fff1f1;color:#d34b53}@media(max-width:900px){.automation-grid{grid-template-columns:1fr}}@media(max-width:560px){.form-section{grid-template-columns:1fr}.form-section strong{grid-column:auto}.page-heading{align-items:flex-start}}
</style>

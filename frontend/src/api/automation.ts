import api from './http'
export type RuleAction = 'SET_PRIORITY' | 'NOTIFY_ADMIN'
export type TicketPriority = 'LOW' | 'NORMAL' | 'HIGH'
export interface AutomationRule { id:number; name:string; description:string|null; trigger_event:string; conditions:{strategy?:Strategy;category_id?:number;priority?:TicketPriority}; action_type:RuleAction; action_value:TicketPriority|null; priority:number; is_enabled:boolean; created_at:string; updated_at:string }
export interface AutomationRuleWrite { name:string; description:string|null; conditions:{strategy?:Strategy;category_id?:number;priority?:TicketPriority}; action_type:RuleAction; action_value:TicketPriority|null; priority:number; is_enabled:boolean }
export const getAutomationRules = () => api.get<AutomationRule[]>('/automation/rules')
export const createAutomationRule = (data:AutomationRuleWrite) => api.post<AutomationRule>('/automation/rules',data)
export const updateAutomationRule = (id:number,data:AutomationRuleWrite) => api.put<AutomationRule>(`/automation/rules/${id}`,data)
export const deleteAutomationRule = (id:number) => api.delete(`/automation/rules/${id}`)
export type Strategy = 'SUGGEST'|'CLASSIFY'|'AUTO'
export interface TrialResult {
  matched:boolean
  reason?:string
  risk?:boolean
  category?:string
  candidate?:{name:string;active:number;similar:number}
}
export const trialRouting = (data:{title:string;description:string;category_id:number;priority:TicketPriority;conditions:AutomationRuleWrite['conditions']}) =>
  api.post<TrialResult>('/automation/rules/trial',data)

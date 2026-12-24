import {normalizePackageId} from '../mod/lib/modIdentity.js'
import {readonlyReport} from './logGraph.js'

export function filterIssues(issues, filter, search) {
  const query = search.trim().replace(/^#/, '').toLowerCase()
  return issues.filter(row => {
    if (filter !== 'all' && row.level !== filter && row.confidence !== filter) return false
    if (!query) return true
    const fields = [row.title, row.reason, row.target_line, row.ref, row.stack, row.evidence,
      ...(row.mods||[]).flatMap(m=>[m.package_id,m.name]),
      ...(row.children||[]).flatMap(i=>[i.title,i.ref,i.target_line,i.evidence])]
    return fields.some(s=>String(s??'').toLowerCase().includes(query))
  })
}

export function trialCandidates(issues, base) {
  const byId = new Map()
  for (const token of base) {
    const pid = normalizePackageId(token)
    byId.set(pid, byId.has(pid) ? null : token)
  }
  return [...new Set(issues.flatMap(row=>['suspected','confirmed'].includes(row.confidence)
    ? (row.trial||[]).map(pid=>byId.get(normalizePackageId(pid))).filter(Boolean) : []))]
}

// The assistant already ran. Only send local, structured rows to the profile archive.
export async function archiveLogAnswer(api, session, message, profile, currentProfile) {
  if (!api?.diagnosis_reports || !profile || currentProfile()!==profile ||
      session.assistantId!=='assistant.log_game' || !session.filename || !message.logIssues?.length ||
      message.diagnosisId || message.diagnosisSaving) return
  message.diagnosisSaving=true
  message.diagnosisError=''
  message.diagnosisProfile=profile
  try {
    const response=await api.diagnosis_reports(profile,'assistant',{
      filename:session.filename, issues:message.logIssues,
    })
    if (currentProfile()!==profile) return
    if (response?.status!=='success' || !response.data?.id) throw Error(response?.message || '')
    message.diagnosisId=response.data.id
    if (response.data.graph?.problems?.length) {
      const {graph,profile:owner,id,filename,base,totals,source}=response.data
      // Keep the interactive view, not another copy of thousands of stacks, checks and actions in chat.
      const issues=(response.data.issues||[]).map(({children,stack,...card})=>card)
      message.diagnosisReport=Object.freeze({graph,profile:owner,id,filename,base,totals,source,issues})
    }
    while (message.diagnosisPending?.length && currentProfile()===profile) {
      const action=message.diagnosisPending[0]
      await recordLogAction(api,message,action.kind,action.ids)
      message.diagnosisPending.shift()
    }
  } catch (err) {
    if (currentProfile()!==profile) return
    if (!message.diagnosisId) message.diagnosisReport=readonlyReport(session.filename,message.logIssues)
    message.diagnosisError=err?.message || '无法保存诊断建议'
  } finally {
    message.diagnosisSaving=false
  }
}

export async function recordLogAction(api,message,kind,ids) {
  if (!message.diagnosisId) {
    message.diagnosisPending ||= []
    message.diagnosisPending.push({kind,ids})
    return
  }
  const response=await api.diagnosis_reports(message.diagnosisProfile,'record',{id:message.diagnosisId,kind,ids})
  if(response?.status!=='success') throw Error(response?.message || '未保存操作记录')
}

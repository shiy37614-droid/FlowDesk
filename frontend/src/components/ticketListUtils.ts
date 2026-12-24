export const statuses = {
  OPEN: '待处理',
  ASSIGNED: '已分配',
  IN_PROGRESS: '处理中',
  RESOLVED: '已解决',
  CLOSED: '已关闭',
}

export const priorities = {
  LOW: '低',
  NORMAL: '普通',
  HIGH: '高',
}

// API 返回的无时区时间来自 UTC 数据库。展示和日期筛选都使用浏览器本地时区。
export function ticketDate(value: string) {
  return new Date(/Z$|[+-]\d\d:\d\d$/i.test(value) ? value : value + 'Z')
}

export function localTime(value: string) {
  const date = ticketDate(value)
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
      })
}

export function midnight(day: string, next = false) {
  const date = new Date(day + 'T00:00:00')
  if (next) date.setDate(date.getDate() + 1)
  return date.toISOString()
}


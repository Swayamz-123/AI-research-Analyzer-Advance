const base = (import.meta.env?.VITE_API_BASE_URL || 'http://localhost:8000').replace(/\/$/, '')

async function request(path, body, timeout) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), timeout)
  try {
    const response = await fetch(base + '/api/' + path, {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify(body), signal: controller.signal
    })
    const data = await response.json().catch(error => {
      if (controller.signal.aborted) throw error
      return null
    })
    if (!response.ok || !data) {
      throw new Error(typeof data?.detail === 'string' ? data.detail : 'Request failed. Check the input and try again.')
    }
    return data
  } catch (error) {
    if (controller.signal.aborted) throw new Error(path === 'process-topic'
      ? 'Research timed out. The server may still be processing the papers. Wait before retrying to avoid duplicate work.'
      : 'Request timed out. Please try again.')
    if (error instanceof TypeError) throw new Error('Cannot reach ScholarMind. Check the API server.')
    throw error
  } finally {
    clearTimeout(timer)
  }
}

export const processTopic = topic => request('process-topic', {topic}, 240000)
export const queryRAG = (session_id, question) => request('query-rag', {session_id, question}, 90000)

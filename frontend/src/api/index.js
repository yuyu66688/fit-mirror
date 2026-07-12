import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 180000 })

http.interceptors.response.use((res) => {
  const body = res.data
  if (body && body.code === 200) return body.data
  return Promise.reject(new Error(body?.message || '请求失败'))
})

export const api = {
  health: () => http.get('/health'),
  listSkus: (params) => http.get('/sku', { params }),
  getSku: (id) => http.get(`/sku/${id}`),
  getSkuWorkspace: (id) => http.get(`/sku/${id}/workspace`),
  createSku: (formData) => http.post('/sku', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  updateSku: (id, formData) => http.put(`/sku/${id}`, formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  startGeneration: (payload) => http.post('/generation/start', payload),
  resumeGeneration: (payload) => http.post('/generation/resume', payload),
  ensureGenerationJob: (payload) => http.post('/generation/ensure', payload),
  getLatestJob: (skuId) => http.get(`/generation/sku/${skuId}/latest`),
  getJob: (id) => http.get(`/generation/${id}`),
  createSession: (payload) => http.post('/chat/session', payload),
  listSessions: (userId) => http.get('/chat/sessions', { params: { user_id: userId } }),
  deleteSession: (sessionId, userId = 'guest') => http.delete(`/chat/session/${sessionId}`, { params: { user_id: userId } }),
  getHistory: (sessionId) => http.get(`/chat/session/${sessionId}/history`),
  sendMessage: (payload) => http.post('/chat/message', payload),
  sendComposeMessage: (formData) => http.post('/chat/message/compose', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  introduceProduct: (skuId, formData) => http.post(`/chat/product/${skuId}`, formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  startTryon: (formData) => http.post('/chat/tryon', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  getCatalog: () => http.get('/chat/catalog'),
  listKnowledge: (docType = 'all') => http.get('/knowledge/list', { params: { doc_type: docType } }),
  previewKnowledge: (id) => http.get(`/knowledge/${id}/preview`),
  uploadKnowledge: (formData) => http.post('/knowledge/upload', formData, { headers: { 'Content-Type': 'multipart/form-data' } }),
  deleteKnowledge: (id) => http.delete(`/knowledge/${id}`),
  getMetadata: () => http.get('/metadata'),
}

export default http

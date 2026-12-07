const STORAGE_KEY_API = 'voicecover_api_base_url';
const DEFAULT_API_URL = 'http://127.0.0.1:8000';

function normalizeBaseUrl(raw) {
  const s = (raw || '').trim();
  if (!s) return DEFAULT_API_URL;
  return s.endsWith('/') ? s.slice(0, -1) : s;
}

function getBaseUrl() {
  try {
    const saved = wx.getStorageSync(STORAGE_KEY_API);
    return normalizeBaseUrl(saved || DEFAULT_API_URL);
  } catch (e) {
    return DEFAULT_API_URL;
  }
}

function setBaseUrl(url) {
  const normalized = normalizeBaseUrl(url);
  wx.setStorageSync(STORAGE_KEY_API, normalized);
  return normalized;
}

function resolveMediaUrl(pathOrUrl) {
  if (!pathOrUrl) return '';
  if (pathOrUrl.startsWith('http://') || pathOrUrl.startsWith('https://')) {
    return pathOrUrl;
  }
  return `${getBaseUrl()}${pathOrUrl}`;
}

function toWebSocketUrl(path) {
  const base = getBaseUrl()
    .replace(/^https:\/\//, 'wss://')
    .replace(/^http:\/\//, 'ws://');
  return `${base}${path}`;
}

function request(method, path, data) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: `${getBaseUrl()}${path}`,
      method,
      data,
      header: { 'Content-Type': 'application/json' },
      timeout: 30000,
      success(res) {
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
        } else {
          const detail = (res.data && res.data.detail) || `HTTP ${res.statusCode}`;
          reject(new Error(typeof detail === 'string' ? detail : JSON.stringify(detail)));
        }
      },
      fail(err) {
        reject(new Error((err && err.errMsg) || '网络请求失败，请检查后端地址'));
      },
    });
  });
}

function uploadFile(path, filePath, formData) {
  return new Promise((resolve, reject) => {
    wx.uploadFile({
      url: `${getBaseUrl()}${path}`,
      filePath,
      name: 'file',
      formData: formData || {},
      timeout: 120000,
      success(res) {
        let parsed = null;
        try {
          parsed = JSON.parse(res.data);
        } catch (e) {
          parsed = { detail: res.data };
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(parsed);
        } else {
          reject(new Error((parsed && parsed.detail) || `上传失败 (${res.statusCode})`));
        }
      },
      fail(err) {
        reject(new Error((err && err.errMsg) || '音频上传失败'));
      },
    });
  });
}

async function checkHealth() {
  try {
    const res = await request('GET', '/health');
    return Boolean(res && res.status === 'ok');
  } catch (e) {
    return false;
  }
}

module.exports = {
  DEFAULT_API_URL,
  normalizeBaseUrl,
  getBaseUrl,
  setBaseUrl,
  resolveMediaUrl,
  toWebSocketUrl,
  checkHealth,
  createLivenessChallenge: () => request('POST', '/api/v1/voices/liveness-challenge'),
  listVoices: () => request('GET', '/api/v1/voices'),
  uploadVoice: (filePath, formData) => uploadFile('/api/v1/voices', filePath, formData),
  deleteVoice: (voiceId) => request('DELETE', `/api/v1/voices/${voiceId}`),
  listSongs: (voiceId) =>
    request('GET', voiceId ? `/api/v1/songs?recommended_for_voice=${encodeURIComponent(voiceId)}` : '/api/v1/songs'),
  importSong: (filePath, title) => uploadFile('/api/v1/songs/import', filePath, { title: title || '微信导入歌曲' }),
  createCoverJob: (payload) => request('POST', '/api/v1/covers', payload),
  getCoverJob: (jobId) => request('GET', `/api/v1/covers/${jobId}`),
  verifyWatermark: (jobId) => request('POST', `/api/v1/covers/${jobId}/verify-watermark`),
};

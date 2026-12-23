const BASE = import.meta.env.VITE_API_URL || '/api';

async function call(path, options) {
  let response;
  try {
    response = await fetch(BASE + path, options);
  } catch {
    throw new Error('Não foi possível conectar à API. Verifique se os serviços estão no ar.');
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === 'string' ? body.detail : `A API respondeu com o erro ${response.status}.`);
  }
  return body;
}

export const listExams = () => call('/dicom-files');

export const analyzeStored = (id) => call(`/predict-pacs/${id}`, { method: 'POST' });

export function analyzeFile(file, save) {
  const form = new FormData();
  form.append('file', file);
  form.append('save', save);
  return call('/predict', { method: 'POST', body: form });
}

// Nomes do modelo em português
const NAMES = {
  Atelectasis: 'Atelectasia',
  Consolidation: 'Consolidação',
  Infiltration: 'Infiltração',
  Pneumothorax: 'Pneumotórax',
  Edema: 'Edema',
  Emphysema: 'Enfisema',
  Fibrosis: 'Fibrose',
  Effusion: 'Derrame pleural',
  Pneumonia: 'Pneumonia',
  Pleural_Thickening: 'Espessamento pleural',
  Cardiomegaly: 'Cardiomegalia',
  Nodule: 'Nódulo',
  Mass: 'Massa',
  Hernia: 'Hérnia',
  'Lung Lesion': 'Lesão pulmonar',
  Fracture: 'Fratura',
  'Lung Opacity': 'Opacidade pulmonar',
  'Enlarged Cardiomediastinum': 'Cardiomediastino alargado',
};

/** Achados do maior para o menor valor. */
export function toFindings(predictions) {
  return Object.entries(predictions)
    .map(([key, score]) => ({ key, name: NAMES[key] ?? key, score }))
    .sort((a, b) => b.score - a.score);
}

/** Data DICOM (AAAAMMDD) no formato brasileiro. */
export function formatDate(date) {
  const parts = /^(\d{4})(\d{2})(\d{2})$/.exec(date ?? '');
  return parts ? `${parts[3]}/${parts[2]}/${parts[1]}` : '';
}

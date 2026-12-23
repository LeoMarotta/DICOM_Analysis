import { useCallback, useEffect, useState } from 'react';
import { analyzeFile, analyzeStored, listExams } from './api';
import { formatDate, toFindings } from './findings';

// Muitos achados ficam em 50 ou 51, então só destacamos os que se afastam do corte
const percent = (score) => Math.round(score * 100);
const isStrong = (score) => percent(score) >= 60;

const panel = 'rounded-lg border border-slate-700 bg-slate-900';

function UploadForm({ busy, onAnalyze }) {
  const [file, setFile] = useState(null);
  const [save, setSave] = useState(false);
  const [dragging, setDragging] = useState(false);

  const drop = (event) => {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files[0]) setFile(event.dataTransfer.files[0]);
  };

  return (
    <form
      className={`${panel} p-4`}
      onSubmit={(event) => {
        event.preventDefault();
        onAnalyze(() => analyzeFile(file, save), null, save);
      }}
    >
      <h2 className="mb-3 font-semibold">Enviar arquivo</h2>
      <label
        onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
        className={`block cursor-pointer rounded border border-dashed p-5 text-center text-sm focus-within:border-sky-300 ${dragging ? 'border-sky-300 bg-slate-800' : 'border-slate-500 hover:bg-slate-800'}`}
      >
        <input type="file" className="sr-only" onChange={(event) => setFile(event.target.files[0] ?? null)} />
        <span className="break-all">{file ? file.name : 'Escolha um arquivo DICOM ou arraste até aqui'}</span>
      </label>
      <label className="my-3 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={save} onChange={(event) => setSave(event.target.checked)} />
        Guardar no PACS depois de analisar
      </label>
      <button disabled={!file || busy} className="w-full rounded bg-sky-700 py-2.5 font-semibold text-white hover:bg-sky-600 disabled:bg-slate-700 disabled:text-slate-400">
        Analisar
      </button>
    </form>
  );
}

function ExamList({ exams, error, selected, busy, onRefresh, onPick }) {
  return (
    <section className={`${panel} flex min-h-0 flex-col p-4`}>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-semibold">Exames no PACS</h2>
        <button onClick={onRefresh} className="text-sm text-sky-300 hover:underline">Atualizar</button>
      </div>
      {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
      {!error && !exams && <p className="text-sm text-slate-400">Carregando…</p>}
      {!error && exams?.length === 0 && <p className="text-sm text-slate-400">Nenhum exame guardado. Envie um arquivo e marque a opção de guardar.</p>}
      {!error && exams?.length > 0 && (
        <ul className="max-h-96 space-y-1 overflow-y-auto">
          {exams.map((exam) => (
            <li key={exam.id}>
              <button
                disabled={busy}
                aria-pressed={exam.id === selected}
                onClick={() => onPick(exam.id)}
                className={`w-full rounded px-3 py-2 text-left hover:bg-slate-800 ${exam.id === selected ? 'bg-slate-700' : ''}`}
              >
                <span className="block break-words font-medium">{exam.patient_id || exam.patient_name || 'Sem identificação'}</span>
                <span className="block text-sm text-slate-400">
                  {[exam.study_description, formatDate(exam.study_date), exam.modality].filter(Boolean).join(' · ') || 'Sem descrição'}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Result({ result }) {
  const findings = toFindings(result.predictions);
  const strong = findings.filter((finding) => isStrong(finding.score)).length;
  return (
    <>
      <div className="mb-4">
        <h2 className="text-xl font-semibold">{result.patient_id || 'Sem identificação'}</h2>
        <p className="text-slate-400">{[result.study_description, formatDate(result.study_date)].filter(Boolean).join(' · ')}</p>
      </div>
      {result.warnings.map((warning) => (
        <p key={warning} className="mb-4 rounded border border-amber-500 bg-amber-950 p-3 text-amber-100">{warning}</p>
      ))}
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <a href={`data:image/png;base64,${result.image_base64}`} download={`${result.patient_id || 'exame'}.png`} title="Baixar imagem em PNG" className="block bg-black">
          <img src={`data:image/png;base64,${result.image_base64}`} alt="Radiografia analisada" className="mx-auto max-h-[70vh] object-contain" />
        </a>
        <div>
          <p className="mb-3 text-sm text-slate-300">
            {strong === 0 ? 'Nenhum achado com sinal forte' : strong === 1 ? '1 achado com sinal forte' : `${strong} achados com sinal forte`} (60 ou mais). O corte do modelo é 50, e valores perto dele são inconclusivos.
          </p>
          <ul className="space-y-1.5">
            {findings.map(({ key, name, score }) => (
              <li key={key} className="grid grid-cols-[minmax(0,11rem)_1fr_2rem] items-center gap-3 text-sm">
                <span className={isStrong(score) ? 'font-semibold text-amber-200' : ''}>{name}</span>
                <span className="relative h-2.5 bg-slate-800">
                  <span className={`absolute inset-y-0 left-0 ${isStrong(score) ? 'bg-amber-400' : 'bg-sky-600'}`} style={{ width: `${score * 100}%` }} />
                  <span className="absolute inset-y-0 left-1/2 w-px bg-slate-400" />
                </span>
                <span className="text-right tabular-nums">{percent(score)}</span>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-sm text-slate-400">Os valores vão de 0 a 100 e não são a chance de o paciente ter a doença.</p>
        </div>
      </div>
    </>
  );
}

export default function App() {
  const [exams, setExams] = useState(null);
  const [listError, setListError] = useState('');
  const [selected, setSelected] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(async () => {
    try {
      setExams(await listExams());
      setListError('');
    } catch (failure) {
      setListError(failure.message);
    }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const analyze = async (request, id, saved) => {
    setBusy(true);
    setSelected(id);
    setResult(null);
    setError('');
    try {
      const data = await request();
      setResult(data);
      setSelected(data.stored_id);
      if (saved) refresh();
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto flex min-h-screen max-w-7xl flex-col p-4 sm:p-6">
      <header className="mb-5">
        <h1 className="text-2xl font-bold">DICOM Analysis</h1>
        <p className="text-slate-400">Demonstração técnica, sem validação clínica. Não use para diagnóstico nem com dados reais de pacientes.</p>
      </header>
      <div className="grid flex-1 items-start gap-5 md:grid-cols-[20rem_minmax(0,1fr)]">
        <div className="space-y-5">
          <UploadForm busy={busy} onAnalyze={analyze} />
          <ExamList exams={exams} error={listError} selected={selected} busy={busy} onRefresh={refresh} onPick={(id) => analyze(() => analyzeStored(id), id, false)} />
        </div>
        <main aria-live="polite" aria-busy={busy} className={`${panel} min-h-96 p-5`}>
          {busy && <p className="text-slate-300">Analisando…</p>}
          {error && <p role="alert" className="rounded border border-red-500 bg-red-950 p-3 text-red-100">{error}</p>}
          {!busy && !error && !result && <p className="text-slate-400">Envie um arquivo ou escolha um exame do PACS para ver a análise.</p>}
          {result && <Result result={result} />}
        </main>
      </div>
    </div>
  );
}

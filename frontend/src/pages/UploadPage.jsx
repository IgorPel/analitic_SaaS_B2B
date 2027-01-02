import { useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { businessClient, importersClient } from '../api/axios';
import { useAuth } from '../context/AuthContext';
import { clearDataRangeCache } from '../components/dashboard/dateRange';
import ImportIssuesPanel from '../components/issues/ImportIssuesPanel';
import { notifyIssuesChanged } from '../components/issues/issuesApi';

const POLL_INTERVAL_MS = 2000;
const TERMINAL_STATUSES = ['SUCCESS', 'FAILURE'];

export default function UploadPage({type}) {
  const { user } = useAuth();
  const queryClient = useQueryClient();

  const [file, setFile] = useState(null);
  const fileInputRef = useRef(null);
  const [store, setStore] = useState(null);
  const [taskId, setTaskId] = useState(null);

  const [status, setStatus] = useState('IDLE');
  const [uploadError, setUploadError] = useState('');
  const url = type === 'sales' ? '/upload-sales-data/' : '/upload-store-data/';

  const { data: profile } = useQuery({
    queryKey: ['userProfile'],
    queryFn: () => businessClient.get('/auth/me/').then((res) => res.data),
    enabled: !user?.stores,
  });

  const stores = user?.stores || profile?.stores || [];
  const currentStore = store ?? stores[0]?.name ?? '';

  const taskQuery = useQuery({
    queryKey: ['taskStatus', taskId],
    queryFn: async () => {
      const response = await importersClient.get(`/check-status/${taskId}/`);
      const taskData = response.data;

      if (taskData.status === 'SUCCESS' && taskData.result?.status !== 'error') {
        clearDataRangeCache();
        queryClient.invalidateQueries({ queryKey: ['analytics'] });
        queryClient.invalidateQueries({ queryKey: ['userProfile'] });
        notifyIssuesChanged();
      }
      return taskData;
    },
    enabled: Boolean(taskId) && status === 'PROCESSING',
    refetchInterval: (query) =>
      TERMINAL_STATUSES.includes(query.state.data?.status) ? false : POLL_INTERVAL_MS,
    refetchIntervalInBackground: true,
    staleTime: 0,
    gcTime: 0,
  });

  const taskStatus = taskQuery.data?.status;
  const taskResult = taskQuery.data?.result;
  const hasLogicalTaskError =
    taskStatus === 'SUCCESS' && taskResult && typeof taskResult === 'object' && taskResult.status === 'error';

  let effectiveStatus = status;
  if (status === 'PROCESSING') {
    if (taskStatus === 'FAILURE' || hasLogicalTaskError || taskQuery.isError) {
      effectiveStatus = 'ERROR';
    } else if (taskStatus === 'SUCCESS') {
      effectiveStatus = 'SUCCESS';
    }
  }

  const serverPercent =
    taskResult && typeof taskResult === 'object' && typeof taskResult.percent === 'number'
      ? Math.max(0, Math.min(100, taskResult.percent))
      : null;

  const progress =
    effectiveStatus === 'SUCCESS'
      ? 100
      : serverPercent !== null
        ? serverPercent
        : Math.min(15 + taskQuery.dataUpdateCount * 15, 90);

  const errorMessage =
    effectiveStatus === 'ERROR' && status === 'PROCESSING'
      ? (typeof taskResult === 'object' ? taskResult?.message : taskResult) ||
        'Помилка обробки файлу на сервері'
      : uploadError;

  const clearFileInput = () => {
    setFile(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const handleFileChange = (e) => {
    const selectedFile = e.target.files?.[0] ?? null;
    setFile(selectedFile);
    setTaskId(null);
    setStatus('IDLE');
    setUploadError('');
  };

  const handleUpload = async () => {
    if (!file || !currentStore) return;

    setStatus('UPLOADING');
    setUploadError('');
    const formData = new FormData();
    formData.append('file', file);
    formData.append('store_name', currentStore);

    try {

      const response = await importersClient.post(url, formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });

      if (response.data.task_id) {
        clearFileInput();
        setTaskId(response.data.task_id);
        setStatus('PROCESSING');
      }
    } catch (err) {
      console.error(err);
      setStatus('ERROR');
      setUploadError(
        err.response?.data?.file?.[0] ||
        err.response?.data?.store_name?.[0] ||
        err.response?.data?.error ||
        'Помилка завантаження файлу'
      );
    }
  };

  return (
    <div style={{ padding: '2rem', maxWidth: '860px', margin: '0 auto' }}>
      <h2>{type === 'sales' ? 'Завантаження даних продажів (CSV)' : 'Завантаження каталогу товарів (CSV)'}</h2>

      <div style={{ marginBottom: '1.5rem' }}>
        <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: '500' }}>
          Магазин (Store):
        </label>
        <input
          type="text"
          list="store-options"
          placeholder="Введіть назву або оберіть зі списку"
          value={currentStore}
          onChange={(e) => setStore(e.target.value)}
          disabled={effectiveStatus === 'UPLOADING' || effectiveStatus === 'PROCESSING'}
          style={{
            width: '100%',
            padding: '0.6rem',
            boxSizing: 'border-box',
            borderRadius: '6px',
            border: '1px solid #ccc',
          }}
        />
        <datalist id="store-options">
          {stores.map((s) => (
            <option key={s.id} value={s.name}>
            </option>
          ))}
        </datalist>
      </div>

      <div style={{ marginBottom: '1.5rem' }}>
        <label style={{ display: 'block', marginBottom: '0.5rem', fontWeight: '500' }}>
          Оберіть CSV файл:
        </label>
        <input
          ref={fileInputRef}
          type="file"
          accept=".csv"
          onChange={handleFileChange}
          disabled={effectiveStatus === 'UPLOADING' || effectiveStatus === 'PROCESSING'}
        />
      </div>

      <button
        onClick={handleUpload}
        disabled={!file || !currentStore || effectiveStatus === 'UPLOADING' || effectiveStatus === 'PROCESSING'}
        style={{
          padding: '0.6rem 1.2rem',
          cursor: 'pointer',
          background: '#4f46e5',
          color: '#fff',
          border: 'none',
          borderRadius: '6px',
          fontWeight: 'bold',
        }}
      >
        {effectiveStatus === 'UPLOADING' ? 'Відправка...' : 'Завантажити CSV'}
      </button>

      {effectiveStatus === 'PROCESSING' && (
        <div style={{ marginTop: '1.5rem' }}>
          <p>Обробка в базі даних Celery... {progress}%</p>
          <div style={{ width: '100%', background: '#eee', height: '20px', borderRadius: '4px' }}>
            <div
              style={{
                width: `${progress}%`,
                background: '#4caf50',
                height: '100%',
                borderRadius: '4px',
                transition: 'width 0.3s ease',
              }}
            />
          </div>
        </div>
      )}

      {effectiveStatus === 'SUCCESS' && (
        <div style={{ marginTop: '1.5rem' }}>
          <p style={{ color: 'green', fontWeight: 'bold', marginBottom: '1rem' }}>
            ✅ Файл успішно оброблено! Дані готові для аналітики.
          </p>

          {taskId && <ImportIssuesPanel tasksId={[taskId]} title="Знайдено розбіжності" />}
        </div>
      )}

      {effectiveStatus === 'ERROR' && (
        <p style={{ color: 'red', marginTop: '1.5rem', fontWeight: 'bold' }}>
          ❌ {errorMessage}
        </p>
      )}
    </div>
  );
}

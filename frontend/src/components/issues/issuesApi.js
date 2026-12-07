import { useCallback, useEffect, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { importersClient } from '../../api/axios';
import { clearDataRangeCache } from '../dashboard/dateRange';

export const ISSUES_CHANGED_EVENT = 'import-issues:changed';

export const notifyIssuesChanged = (detail) =>
  window.dispatchEvent(new CustomEvent(ISSUES_CHANGED_EVENT, { detail }));

export const issueRowKey = (item) => `${item.entity_type}:${item.store_id}:${item.object_id}`;

export function formatApiError(error) {
  const data = error?.response?.data;
  if (!data) return error?.message || 'Невідома помилка';
  if (typeof data === 'string') return data;

  const flatten = (value, prefix = '') => {
    if (Array.isArray(value)) return value.flatMap((v) => flatten(v, prefix));
    if (value && typeof value === 'object') {
      return Object.entries(value).flatMap(([k, v]) => flatten(v, prefix ? `${prefix}.${k}` : k));
    }
    return [prefix ? `${prefix}: ${value}` : String(value)];
  };

  return flatten(data).join('; ');
}

const EMPTY_LIST_DATA = {
  total_objects: 0,
  total_issues: 0,
  filtered_objects: 0,
  page: 1,
  page_size: 25,
  total_pages: 1,
  filters_meta: { entity_types: [], issue_types: [] },
  results: [],
};

export function useImportIssues({
  tasksId,
  search = '',
  entityType = '',
  issueType = '',
  page = 1,
  pageSize = 25,
} = {}) {
  const idsKey = (tasksId || []).filter(Boolean).join(',');
  const [state, setState] = useState({ data: EMPTY_LIST_DATA, isLoading: true, isError: false });
  const [version, setVersion] = useState(0);

  const refetch = useCallback(() => setVersion((v) => v + 1), []);

  useEffect(() => {
    window.addEventListener(ISSUES_CHANGED_EVENT, refetch);
    return () => window.removeEventListener(ISSUES_CHANGED_EVENT, refetch);
  }, [refetch]);

  useEffect(() => {
    const controller = new AbortController();
    const trimmedSearch = search.trim();

    const timer = setTimeout(() => {
      const params = new URLSearchParams();
      idsKey.split(',').filter(Boolean).forEach((id) => params.append('tasks_id', id));
      if (trimmedSearch) params.append('search', trimmedSearch);
      if (entityType) params.append('entity_type', entityType);
      if (issueType) params.append('issue_type', issueType);
      params.append('page', String(page));
      params.append('page_size', String(pageSize));

      importersClient
        .get('/task-issues/', { params, signal: controller.signal })
        .then((res) => {
          const payload = res.data && typeof res.data === 'object' ? res.data : EMPTY_LIST_DATA;
          setState({ data: payload, isLoading: false, isError: false });
        })
        .catch((err) => {
          if (controller.signal.aborted) return;
          console.error('Не вдалося завантажити розбіжності імпорту:', err);
          setState((prev) => ({ ...prev, isLoading: false, isError: true }));
        });
    }, trimmedSearch ? 250 : 0);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [idsKey, search, entityType, issueType, page, pageSize, version]);

  return { ...state, refetch };
}

export function useIssueObjectDetail({ entityType, storeId, objectId, tasksId, enabled = true }) {
  const idsKey = (tasksId || []).filter(Boolean).join(',');
  const [state, setState] = useState({ data: null, isLoading: Boolean(enabled), isError: false });

  useEffect(() => {
    if (!enabled || !entityType || !storeId || !objectId) return undefined;

    const controller = new AbortController();
    const params = new URLSearchParams({
      entity_type: entityType,
      store_id: storeId,
      object_id: objectId,
    });
    idsKey.split(',').filter(Boolean).forEach((id) => params.append('tasks_id', id));

    importersClient
      .get('/task-issues/object/', { params, signal: controller.signal })
      .then((res) => {
        setState({ data: res.data, isLoading: false, isError: false });
      })
      .catch((err) => {
        if (controller.signal.aborted) return;
        console.error('Не вдалося завантажити деталі об\'єкта:', err);
        setState({ data: null, isLoading: false, isError: true });
      });

    return () => controller.abort();
  }, [enabled, entityType, storeId, objectId, idsKey]);

  return state;
}

export function useResolveIssue() {
  const queryClient = useQueryClient();
  const [isPending, setIsPending] = useState(false);
  const [error, setError] = useState(null);

  const mutate = useCallback(async (payload, { onSuccess } = {}) => {
    setIsPending(true);
    setError(null);
    try {
      const res = await importersClient.post('/task-issues/resolve/', payload);
      clearDataRangeCache();
      queryClient.invalidateQueries({ queryKey: ['analytics'] });
      onSuccess?.(res.data);
      notifyIssuesChanged(res.data);
    } catch (err) {
      setError(err);
    } finally {
      setIsPending(false);
    }
  }, [queryClient]);

  return { mutate, isPending, isError: Boolean(error), error };
}

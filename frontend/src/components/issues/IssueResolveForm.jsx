import { useState } from 'react';
import { formatApiError, useIssueObjectDetail, useResolveIssue } from './issuesApi';

const CUSTOM = '__custom__';

function DynamicInput({ config, value, onChange, disabled, placeholder }) {
  const style = {
    width: '100%',
    padding: '0.45rem 0.6rem',
    border: '1px solid #d1d5db',
    borderRadius: '6px',
    boxSizing: 'border-box',
    fontSize: '0.85rem',
    background: '#fff',
  };

  if (config.input_type === 'select') {
    return (
      <select value={value ?? ''} onChange={(e) => onChange(e.target.value)} disabled={disabled} style={style}>
        <option value="">— оберіть значення —</option>
        {(config.choices || []).map((choice) => (
          <option key={choice.value} value={choice.value}>{choice.label}</option>
        ))}
      </select>
    );
  }

  if (config.input_type === 'multiselect') {
    const selected = new Set((value || []).map(Number));
    const choices = config.choices || [];
    if (!choices.length) {
      return <span style={{ fontSize: '0.8rem', color: '#6b7280' }}>Категорій ще немає.</span>;
    }

    const toggle = (id) => {
      const next = new Set(selected);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      onChange([...next].sort((a, b) => a - b));
    };

    return (
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          gap: '0.35rem',
          maxHeight: '140px',
          overflowY: 'auto',
          border: '1px solid #d1d5db',
          borderRadius: '6px',
          padding: '0.45rem 0.6rem',
          background: '#fff',
        }}
      >
        {choices.map((choice) => {
          const numId = Number(choice.value);
          return (
            <label key={choice.value} style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.82rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={selected.has(numId)}
                onChange={() => toggle(numId)}
                disabled={disabled}
              />
              <span>{choice.label}</span>
            </label>
          );
        })}
      </div>
    );
  }

  return (
    <input
      type={config.input_type || 'text'}
      value={value ?? ''}
      min={config.input_type === 'number' ? 0 : undefined}
      step={config.input_type === 'number' ? '0.01' : undefined}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
      placeholder={placeholder}
      style={style}
    />
  );
}

function DbStateSummary({ detail }) {
  if (!detail.exists_in_db) {
    return (
      <div
        style={{
          background: '#fef2f2',
          border: '1px solid #fecaca',
          color: '#b91c1c',
          borderRadius: '8px',
          padding: '0.65rem 0.9rem',
          fontSize: '0.82rem',
        }}
      >
        Об'єкт не знайдено в базі для цього магазину. Ви можете закрити ці розбіжності без змін.
      </div>
    );
  }

  if (!detail.current_db_summary?.length) return null;

  return (
    <div
      style={{
        background: '#fff',
        border: '1px solid #e5e7eb',
        borderRadius: '8px',
        padding: '0.6rem 0.9rem',
        display: 'flex',
        flexWrap: 'wrap',
        gap: '0.5rem 1.25rem',
        fontSize: '0.8rem',
      }}
    >
      <span style={{ fontWeight: 600, color: '#4b5563' }}>Поточний стан у базі:</span>
      {detail.current_db_summary.map((entry) => (
        <span key={entry.label} style={{ color: '#6b7280' }}>
          {entry.label}: <strong style={{ color: '#111827', fontWeight: 500 }}>{entry.value}</strong>
        </span>
      ))}
    </div>
  );
}

function ConflictFieldChoice({ config, state, onChange, disabled }) {
  const name = `${config.issue_type}-${config.field}`;

  return (
    <fieldset style={{ border: '1px solid #e5e7eb', borderRadius: '8px', padding: '0.75rem 1rem', margin: 0 }}>
      <legend style={{ padding: '0 0.4rem', fontSize: '0.85rem', fontWeight: 600, color: '#374151' }}>
        {config.label}
        {config.issue_label && (
          <span style={{ marginLeft: '0.5rem', fontSize: '0.72rem', fontWeight: 500, color: '#6b7280' }}>
            {config.issue_label}
          </span>
        )}
      </legend>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem' }}>
        {(config.options || []).map((opt) => (
          <label key={opt.value} style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.85rem', cursor: 'pointer' }}>
            <input
              type="radio"
              name={name}
              checked={state.choice === opt.value}
              onChange={() => onChange({ ...state, choice: opt.value })}
              disabled={disabled}
            />
            <span style={{ fontWeight: 500, color: '#111827' }}>{opt.label}</span>
            <span style={{ fontSize: '0.72rem', color: '#9ca3af' }}>{opt.source}</span>
          </label>
        ))}

        <label style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontSize: '0.85rem', cursor: 'pointer' }}>
          <input
            type="radio"
            name={name}
            checked={state.choice === CUSTOM}
            onChange={() => onChange({ ...state, choice: CUSTOM })}
            disabled={disabled}
          />
          <span style={{ color: '#4b5563' }}>Інше значення</span>
        </label>

        {state.choice === CUSTOM && (
          <div style={{ paddingLeft: '1.6rem' }}>
            <DynamicInput
              config={config}
              value={state.custom}
              onChange={(custom) => onChange({ ...state, custom })}
              disabled={disabled}
              placeholder="Введіть власне значення"
            />
          </div>
        )}
      </div>
    </fieldset>
  );
}

const sameIdList = (a = [], b = []) => {
  const norm = (arr) => JSON.stringify([...arr].map(Number).sort((x, y) => x - y));
  return norm(a) === norm(b);
};

function IssueResolveFormContent({ detail, onResolved, onCancel }) {
  const conflictFields = detail.conflict_fields || [];
  const extraFields = detail.extra_fields || [];

  const [conflictValues, setConflictValues] = useState(() =>
    Object.fromEntries(
      conflictFields.map((f) => [
        f.field,
        {
          choice: f.default_choice ?? CUSTOM,
          custom: f.current_value ?? '',
        },
      ])
    )
  );

  const [extraValues, setExtraValues] = useState(() =>
    Object.fromEntries(
      extraFields.map((f) => [
        f.field,
        f.input_type === 'multiselect' ? [...(f.current_value || [])] : (f.current_value ?? ''),
      ])
    )
  );

  const [showAllFields, setShowAllFields] = useState(false);
  const [validationError, setValidationError] = useState('');
  const resolveMutation = useResolveIssue();
  const isPending = resolveMutation.isPending;

  const submit = (resolvedData) => {
    setValidationError('');
    resolveMutation.mutate(
      {
        issue_ids: detail.issue_ids,
        entity_type: detail.entity_type,
        object_id: detail.object_id,
        store_id: detail.store_id,
        resolved_data: resolvedData,
      },
      { onSuccess: (result) => onResolved?.(result) }
    );
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!detail.exists_in_db) return;

    const resolvedData = {};
    for (const config of conflictFields) {
      const state = conflictValues[config.field];
      const value = state.choice === CUSTOM ? String(state.custom ?? '').trim() : state.choice;
      if (!value) {
        setValidationError(`Заповніть поле «${config.label}»`);
        return;
      }
      resolvedData[config.field] = value;
    }

    for (const config of extraFields) {
      if (config.input_type === 'multiselect') {
        const currentIds = extraValues[config.field] || [];
        const initialIds = config.current_value || [];
        if (!sameIdList(currentIds, initialIds)) {
          resolvedData[config.field] = currentIds.map(Number);
        }
        continue;
      }

      const current = String(extraValues[config.field] ?? '').trim();
      const initial = String(config.current_value ?? '').trim();
      if (current !== initial) {
        if (!current) {
          setValidationError(`Заповніть поле «${config.label}»`);
          return;
        }
        resolvedData[config.field] = current;
      }
    }

    submit(resolvedData);
  };

  const handleKeepAsIs = () => {
    if (window.confirm('Позначити розбіжності як переглянуті без змін у базі?')) {
      submit({});
    }
  };

  const errorText = validationError || (resolveMutation.isError ? formatApiError(resolveMutation.error) : '');

  return (
    <form
      onSubmit={handleSubmit}
      style={{
        display: 'flex',
        flexDirection: 'column',
        gap: '0.75rem',
        padding: '1rem',
        background: '#f9fafb',
        borderTop: '1px solid #e5e7eb',
      }}
    >
      <DbStateSummary detail={detail} />

      {detail.exists_in_db && conflictFields.map((config) => (
        <ConflictFieldChoice
          key={`${config.issue_type}-${config.field}`}
          config={config}
          state={conflictValues[config.field]}
          onChange={(state) => setConflictValues((prev) => ({ ...prev, [config.field]: state }))}
          disabled={isPending}
        />
      ))}

      {extraFields.length > 0 && (
        <div>
          <button
            type="button"
            onClick={() => setShowAllFields((v) => !v)}
            disabled={isPending}
            style={{
              background: 'transparent',
              border: '1px dashed #9ca3af',
              borderRadius: '6px',
              padding: '0.35rem 0.75rem',
              cursor: 'pointer',
              fontSize: '0.8rem',
              color: '#4b5563',
              fontWeight: 500,
            }}
          >
            {showAllFields ? 'Сховати інші поля' : '✏️ Редагувати інші поля'}
          </button>

          {showAllFields && (
            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(auto-fit, minmax(210px, 1fr))',
                gap: '0.75rem',
                marginTop: '0.65rem',
                padding: '0.75rem',
                background: '#fff',
                border: '1px solid #e5e7eb',
                borderRadius: '8px',
              }}
            >
              {extraFields.map((config) => (
                <label key={config.field} style={{ display: 'flex', flexDirection: 'column', gap: '0.3rem', fontSize: '0.8rem', color: '#374151', fontWeight: 500 }}>
                  <span>{config.label}</span>
                  <DynamicInput
                    config={config}
                    value={extraValues[config.field]}
                    onChange={(val) => setExtraValues((prev) => ({ ...prev, [config.field]: val }))}
                    disabled={isPending}
                    placeholder={config.label}
                  />
                </label>
              ))}
            </div>
          )}
        </div>
      )}

      {errorText && (
        <div style={{ background: '#fee2e2', color: '#b91c1c', padding: '0.5rem 0.75rem', borderRadius: '6px', fontSize: '0.8rem' }}>
          {errorText}
        </div>
      )}

      <div style={{ display: 'flex', gap: '0.5rem', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
        <button
          type="button"
          onClick={onCancel}
          disabled={isPending}
          style={{ padding: '0.45rem 0.9rem', background: 'transparent', border: '1px solid #d1d5db', borderRadius: '6px', cursor: 'pointer', fontSize: '0.85rem' }}
        >
          Скасувати
        </button>
        <button
          type="button"
          onClick={handleKeepAsIs}
          disabled={isPending}
          style={{ padding: '0.45rem 0.9rem', background: '#fff', color: '#4b5563', border: '1px solid #d1d5db', borderRadius: '6px', cursor: 'pointer', fontSize: '0.85rem' }}
        >
          {detail.exists_in_db ? 'Залишити як є' : 'Закрити без змін'}
        </button>
        {detail.exists_in_db && (conflictFields.length > 0 || showAllFields) && (
          <button
            type="submit"
            disabled={isPending}
            style={{
              padding: '0.45rem 1rem',
              background: '#4f46e5',
              color: '#fff',
              border: 'none',
              borderRadius: '6px',
              cursor: isPending ? 'wait' : 'pointer',
              opacity: isPending ? 0.7 : 1,
              fontWeight: 600,
              fontSize: '0.85rem',
            }}
          >
            {isPending ? 'Збереження...' : 'Застосувати'}
          </button>
        )}
      </div>
    </form>
  );
}

export default function IssueResolveForm({ item, tasksId, onResolved, onCancel }) {
  const { data: detail, isLoading, isError } = useIssueObjectDetail({
    entityType: item.entity_type,
    storeId: item.store_id,
    objectId: item.object_id,
    tasksId,
    enabled: true,
  });

  if (isLoading) {
    return (
      <div style={{ padding: '1rem', background: '#f9fafb', borderTop: '1px solid #e5e7eb', fontSize: '0.85rem', color: '#6b7280' }}>
        Завантаження даних об'єкта...
      </div>
    );
  }

  if (isError || !detail) {
    return (
      <div style={{ padding: '1rem', background: '#fef2f2', borderTop: '1px solid #fecaca', display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '1rem' }}>
        <span style={{ fontSize: '0.85rem', color: '#b91c1c' }}>Не вдалося завантажити деталі об'єкта.</span>
        <button
          type="button"
          onClick={onCancel}
          style={{ padding: '0.35rem 0.75rem', background: '#fff', border: '1px solid #d1d5db', borderRadius: '6px', cursor: 'pointer', fontSize: '0.8rem' }}
        >
          Закрити
        </button>
      </div>
    );
  }

  const formKey = `${detail.entity_type}:${detail.store_id}:${detail.object_id}:${detail.issue_ids.join(',')}`;

  return (
    <IssueResolveFormContent
      key={formKey}
      detail={detail}
      onResolved={onResolved}
      onCancel={onCancel}
    />
  );
}

import { useState } from 'react';
import IssueResolveForm from './IssueResolveForm';
import { issueRowKey, useImportIssues } from './issuesApi';

const BADGE_COLORS = {
  CUSTOMER_MISMATCH: { color: '#dc2626', bg: '#fee2e2' },
  STATUS_MISMATCH: { color: '#d97706', bg: '#fef3c7' },
  DATE_MISMATCH: { color: '#2563eb', bg: '#dbeafe' },
  MISSING_SKU: { color: '#7c3aed', bg: '#ede9fe' },
};

const DEFAULT_BADGE_COLOR = { color: '#374151', bg: '#f3f4f6' };

function formatRows(rows = []) {
  if (!rows.length) return null;
  const shown = rows.slice(0, 5).join(', ');
  return rows.length > 5 ? `${shown} … (+${rows.length - 5})` : shown;
}

function IssueRow({ item, tasksId, isOpen, onToggle }) {
  const rowsText = formatRows(item.rows);

  return (
    <div style={{ border: '1px solid #e5e7eb', borderRadius: '8px', background: '#fff', overflow: 'hidden', flexShrink: 0 }}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={isOpen}
        style={{
          width: '100%',
          display: 'flex',
          alignItems: 'center',
          gap: '0.75rem',
          padding: '0.65rem 0.9rem',
          background: isOpen ? '#f5f3ff' : 'transparent',
          border: 'none',
          cursor: 'pointer',
          textAlign: 'left',
          flexWrap: 'wrap',
        }}
      >
        <span
          style={{
            fontSize: '0.7rem',
            fontWeight: 600,
            textTransform: 'uppercase',
            color: '#6b7280',
            background: '#f3f4f6',
            padding: '2px 8px',
            borderRadius: '999px',
          }}
        >
          {item.entity_label || item.entity_type}
        </span>

        <span style={{ fontWeight: 600, color: '#111827', fontFamily: 'monospace', fontSize: '0.9rem' }}>
          {item.object_id}
        </span>

        <span style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
          {(item.conflicts || []).map((conflict) => {
            const style = BADGE_COLORS[conflict.type] || DEFAULT_BADGE_COLOR;
            return (
              <span
                key={conflict.type}
                style={{
                  fontSize: '0.72rem',
                  fontWeight: 500,
                  color: style.color,
                  background: style.bg,
                  padding: '2px 8px',
                  borderRadius: '999px',
                }}
              >
                {conflict.label}
                {conflict.count > 1 && ` ×${conflict.count}`}
              </span>
            );
          })}
        </span>

        <span style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: '0.75rem', fontSize: '0.75rem', color: '#9ca3af' }}>
          {rowsText && <span>Рядки: {rowsText}</span>}
          {item.file_name && <span title={item.file_name}>📄 {item.file_name}</span>}
          <span>{item.total_issues} шт.</span>
          <span style={{ transform: isOpen ? 'rotate(180deg)' : 'none', transition: 'transform 0.2s', color: '#6b7280' }}>▾</span>
        </span>
      </button>

      {isOpen && (
        <IssueResolveForm
          item={item}
          tasksId={tasksId}
          onResolved={onToggle}
          onCancel={onToggle}
        />
      )}
    </div>
  );
}

const filterControlStyle = {
  padding: '0.4rem 0.65rem',
  border: '1px solid #fcd34d',
  borderRadius: '6px',
  background: '#fff',
  fontSize: '0.82rem',
  color: '#374151',
};

const pageBtnStyle = (disabled) => ({
  padding: '0.3rem 0.7rem',
  background: disabled ? '#f9fafb' : '#fff',
  border: '1px solid #d1d5db',
  borderRadius: '6px',
  cursor: disabled ? 'not-allowed' : 'pointer',
  color: disabled ? '#9ca3af' : '#374151',
  fontSize: '0.8rem',
  fontWeight: 500,
});

export default function ImportIssuesPanel({ tasksId, variant = 'page', title }) {
  const isBanner = variant === 'banner';
  const [expanded, setExpanded] = useState(!isBanner);
  const [openKey, setOpenKey] = useState(null);
  const [search, setSearch] = useState('');
  const [entityType, setEntityType] = useState('');
  const [issueType, setIssueType] = useState('');
  const [page, setPage] = useState(1);

  const { data, isLoading, isError } = useImportIssues({
    tasksId,
    search,
    entityType,
    issueType,
    page,
    pageSize: 25,
  });

  if (isLoading) {
    return isBanner ? null : <p style={{ color: '#6b7280', fontSize: '0.85rem' }}>Перевірка розбіжностей...</p>;
  }

  if (isError) {
    return isBanner ? null : (
      <p style={{ color: '#b91c1c', fontSize: '0.85rem' }}>Не вдалося завантажити список розбіжностей.</p>
    );
  }

  if (!data || data.total_objects === 0) return null;

  const {
    total_objects: totalObjects,
    total_issues: totalIssues,
    filtered_objects: filteredObjects,
    page: currentPage,
    page_size: pageSize,
    total_pages: totalPages,
    filters_meta: filtersMeta,
    results,
  } = data;

  const showStart = (currentPage - 1) * pageSize + 1;
  const showEnd = Math.min(currentPage * pageSize, filteredObjects);

  return (
    <section
      style={{
        background: '#fffbeb',
        border: '1px solid #f59e0b',
        borderRadius: '10px',
        padding: isBanner ? '0.75rem 1rem' : '1.25rem',
        marginBottom: isBanner ? '1.25rem' : 0,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '1rem', flexWrap: 'wrap' }}>
        <div>
          <h4 style={{ margin: 0, color: '#b45309', fontSize: '0.95rem' }}>
            ⚠️ {title || 'Розбіжності після імпорту'}: {totalObjects} об'єкт(ів), {totalIssues} запис(ів)
          </h4>
          {expanded && (
            <p style={{ margin: '0.25rem 0 0', fontSize: '0.8rem', color: '#92400e' }}>
              Натисніть на рядок, щоб обрати правильні значення або відредагувати запис.
            </p>
          )}
        </div>

        {isBanner && (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            style={{
              padding: '0.35rem 0.8rem',
              background: '#fff',
              border: '1px solid #f59e0b',
              color: '#b45309',
              borderRadius: '6px',
              cursor: 'pointer',
              fontSize: '0.8rem',
              fontWeight: 600,
            }}
          >
            {expanded ? 'Сховати' : 'Переглянути'}
          </button>
        )}
      </div>

      {expanded && (
        <>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginTop: '0.75rem' }}>
            <input
              type="text"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
                setOpenKey(null);
              }}
              placeholder="Пошук за ID об'єкта або файлом..."
              style={{ ...filterControlStyle, flex: '1 1 200px', minWidth: 0 }}
            />
            <select
              value={entityType}
              onChange={(e) => {
                setEntityType(e.target.value);
                setPage(1);
                setOpenKey(null);
              }}
              style={filterControlStyle}
              aria-label="Фільтр за типом об'єкта"
            >
              <option value="">Усі об'єкти</option>
              {(filtersMeta?.entity_types || []).map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
            <select
              value={issueType}
              onChange={(e) => {
                setIssueType(e.target.value);
                setPage(1);
                setOpenKey(null);
              }}
              style={filterControlStyle}
              aria-label="Фільтр за типом помилки"
            >
              <option value="">Усі типи помилок</option>
              {(filtersMeta?.issue_types || []).map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>

          <div
            style={{
              display: 'flex',
              flexDirection: 'column',
              gap: '0.5rem',
              marginTop: '0.75rem',
              maxHeight: isBanner ? '420px' : '520px',
              overflowY: 'auto',
              paddingRight: '2px',
            }}
          >
            {results.length === 0 ? (
              <p style={{ margin: '0.5rem 0', fontSize: '0.85rem', color: '#92400e', textAlign: 'center' }}>
                За заданим фільтром розбіжностей не знайдено.
              </p>
            ) : (
              results.map((item) => {
                const key = issueRowKey(item);
                return (
                  <IssueRow
                    key={key}
                    item={item}
                    tasksId={tasksId}
                    isOpen={openKey === key}
                    onToggle={() => setOpenKey((prev) => (prev === key ? null : key))}
                  />
                );
              })
            )}
          </div>

          {totalPages > 1 && (
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                gap: '0.75rem',
                marginTop: '0.75rem',
                flexWrap: 'wrap',
              }}
            >
              <span style={{ fontSize: '0.78rem', color: '#92400e' }}>
                Сторінка {currentPage} з {totalPages} (показано {showStart}–{showEnd} з {filteredObjects})
              </span>
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button
                  type="button"
                  disabled={currentPage <= 1}
                  onClick={() => {
                    setPage((p) => Math.max(1, p - 1));
                    setOpenKey(null);
                  }}
                  style={pageBtnStyle(currentPage <= 1)}
                >
                  Попередня
                </button>
                <button
                  type="button"
                  disabled={currentPage >= totalPages}
                  onClick={() => {
                    setPage((p) => Math.min(totalPages, p + 1));
                    setOpenKey(null);
                  }}
                  style={pageBtnStyle(currentPage >= totalPages)}
                >
                  Наступна
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}

import { useState } from 'react';

const formatIsoDate = (date) => date.toISOString().slice(0, 10);

const getNextDateValue = (rows, colKey) => {
  for (let i = rows.length - 1; i >= 0; i -= 1) {
    const raw = rows[i]?.[colKey];
    if (typeof raw === 'string' && /^\d{4}-\d{2}-\d{2}/.test(raw)) {
      const parsed = new Date(`${raw.slice(0, 10)}T00:00:00Z`);
      if (!Number.isNaN(parsed.getTime())) {
        parsed.setUTCDate(parsed.getUTCDate() + 1);
        return formatIsoDate(parsed);
      }
    }
  }
  return formatIsoDate(new Date());
};

const createEmptyRow = (cols, rows) => {
  const nextRow = {};
  const lastRow = rows.length > 0 ? rows[rows.length - 1] : null;

  Object.entries(cols || {}).forEach(([colKey, col]) => {
    if (col.type === 'date') {
      nextRow[colKey] = getNextDateValue(rows, colKey);
    } else if (col.type === 'number') {
      nextRow[colKey] = 0;
    } else {
      nextRow[colKey] = lastRow && typeof lastRow[colKey] === 'string' ? lastRow[colKey] : '';
    }
  });

  return nextRow;
};

const normalizeNumber = (value) => {
  if (value === '' || value === null || value === undefined) return 0;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : 0;
};

const actionButtonStyle = {
  padding: '0.3rem 0.6rem',
  fontSize: '0.78rem',
  borderRadius: '5px',
  border: '1px solid #cbd5e1',
  background: '#ffffff',
  color: '#334155',
  cursor: 'pointer',
  whiteSpace: 'nowrap',
};

const cellInputStyle = {
  width: '100%',
  minWidth: '100px',
  padding: '0.3rem 0.45rem',
  fontSize: '0.82rem',
  borderRadius: '4px',
  border: '1px solid #cbd5e1',
  boxSizing: 'border-box',
  background: '#ffffff',
  color: '#0f172a',
};

const PreviewDataEditor = ({ template, rows, onChange, onReset }) => {
  const [isExpanded, setIsExpanded] = useState(true);
  const [mode, setMode] = useState('table');
  const [jsonText, setJsonText] = useState(() => JSON.stringify(rows, null, 2));
  const [jsonError, setJsonError] = useState('');

  const colEntries = Object.entries(template?.cols || {});

  const switchToJson = () => {
    setJsonText(JSON.stringify(rows, null, 2));
    setJsonError('');
    setMode('json');
  };

  const switchToTable = () => {
    setJsonError('');
    setMode('table');
  };

  const handleAddRow = () => {
    const nextRows = [...rows, createEmptyRow(template?.cols, rows)];
    onChange(nextRows);
    setJsonError('');
    if (mode === 'json') {
      setJsonText(JSON.stringify(nextRows, null, 2));
    }
  };

  const handleClear = () => {
    onChange([]);
    setJsonError('');
    if (mode === 'json') {
      setJsonText('[]');
    }
  };

  const handleReset = () => {
    onReset();
    setJsonError('');
    setMode('table');
  };

  const handleCellChange = (rowIndex, colKey, colType, rawValue) => {
    const nextValue = colType === 'number' ? normalizeNumber(rawValue) : rawValue;
    const nextRows = rows.map((row, index) => (
      index === rowIndex ? { ...row, [colKey]: nextValue } : row
    ));
    onChange(nextRows);
  };

  const handleDeleteRow = (rowIndex) => {
    const nextRows = rows.filter((_, index) => index !== rowIndex);
    onChange(nextRows);
  };

  const handleApplyJson = () => {
    let parsed;
    try {
      parsed = JSON.parse(jsonText);
    } catch {
      setJsonError('Некоректний формат JSON. Перевірте синтаксис (лапки, коми, дужки).');
      return;
    }

    if (!Array.isArray(parsed)) {
      setJsonError('Дані мають бути масивом об’єктів (наприклад: [{ ... }]).');
      return;
    }

    const hasInvalidItem = parsed.some(
      (item) => item === null || typeof item !== 'object' || Array.isArray(item),
    );
    if (hasInvalidItem) {
      setJsonError('Кожен елемент масиву має бути звичайним об’єктом.');
      return;
    }

    const normalizedRows = parsed.map((item) => {
      const nextItem = { ...item };
      colEntries.forEach(([colKey, col]) => {
        if (col.type === 'number') {
          nextItem[colKey] = normalizeNumber(nextItem[colKey]);
        } else if (nextItem[colKey] === undefined || nextItem[colKey] === null) {
          nextItem[colKey] = '';
        }
      });
      return nextItem;
    });

    setJsonError('');
    onChange(normalizedRows);
    setJsonText(JSON.stringify(normalizedRows, null, 2));
  };

  return (
    <div
      style={{
        marginTop: '1.25rem',
        background: '#ffffff',
        border: '1px solid #e2e8f0',
        borderRadius: '8px',
        overflow: 'hidden',
      }}
    >
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '0.5rem',
          padding: '0.65rem 0.85rem',
          background: '#f1f5f9',
          borderBottom: isExpanded ? '1px solid #e2e8f0' : 'none',
        }}
      >
        <button
          type="button"
          onClick={() => setIsExpanded((prev) => !prev)}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '0.4rem',
            background: 'none',
            border: 'none',
            padding: 0,
            cursor: 'pointer',
            fontSize: '0.9rem',
            fontWeight: 600,
            color: '#334155',
          }}
        >
          <span>{isExpanded ? '▾' : '▸'}</span>
          <span>{`Тестові дані для прев'ю (${rows.length})`}</span>
        </button>

        {isExpanded && (
          <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '0.4rem' }}>
            <div
              style={{
                display: 'inline-flex',
                borderRadius: '5px',
                border: '1px solid #cbd5e1',
                overflow: 'hidden',
                marginRight: '0.25rem',
              }}
            >
              <button
                type="button"
                onClick={switchToTable}
                style={{
                  padding: '0.28rem 0.6rem',
                  fontSize: '0.78rem',
                  border: 'none',
                  cursor: 'pointer',
                  background: mode === 'table' ? '#2563eb' : '#ffffff',
                  color: mode === 'table' ? '#ffffff' : '#334155',
                }}
              >
                Таблиця
              </button>
              <button
                type="button"
                onClick={switchToJson}
                style={{
                  padding: '0.28rem 0.6rem',
                  fontSize: '0.78rem',
                  border: 'none',
                  borderLeft: '1px solid #cbd5e1',
                  cursor: 'pointer',
                  background: mode === 'json' ? '#2563eb' : '#ffffff',
                  color: mode === 'json' ? '#ffffff' : '#334155',
                }}
              >
                JSON
              </button>
            </div>

            <button type="button" onClick={handleAddRow} style={actionButtonStyle}>
              + Додати рядок
            </button>
            <button type="button" onClick={handleClear} style={actionButtonStyle}>
              Очистити
            </button>
            <button type="button" onClick={handleReset} style={actionButtonStyle}>
              Скинути
            </button>
          </div>
        )}
      </div>

      {isExpanded && (
        <div style={{ padding: '0.75rem' }}>
          {mode === 'table' ? (
            rows.length === 0 ? (
              <div
                style={{
                  textAlign: 'center',
                  padding: '1.25rem 0.75rem',
                  color: '#64748b',
                  fontSize: '0.85rem',
                }}
              >
                <p style={{ margin: '0 0 0.65rem' }}>Немає тестових рядків для прев’ю.</p>
                <button type="button" onClick={handleAddRow} style={actionButtonStyle}>
                  + Додати рядок
                </button>
              </div>
            ) : (
              <div style={{ maxHeight: '300px', overflowY: 'auto', overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.82rem' }}>
                  <thead>
                    <tr>
                      {colEntries.map(([colKey, col]) => (
                        <th
                          key={colKey}
                          style={{
                            position: 'sticky',
                            top: 0,
                            background: '#f8fafc',
                            borderBottom: '1px solid #cbd5e1',
                            padding: '0.45rem 0.4rem',
                            textAlign: 'left',
                            color: '#334155',
                            fontWeight: 600,
                            zIndex: 1,
                          }}
                        >
                          <div>{col.name}</div>
                          <div style={{ fontSize: '0.72rem', fontWeight: 400, color: '#94a3b8' }}>
                            {colKey}
                          </div>
                        </th>
                      ))}
                      <th
                        style={{
                          position: 'sticky',
                          top: 0,
                          width: '36px',
                          background: '#f8fafc',
                          borderBottom: '1px solid #cbd5e1',
                          padding: '0.45rem 0.3rem',
                          zIndex: 1,
                        }}
                        aria-label="Дії"
                      />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row, rowIndex) => (
                      <tr key={rowIndex}>
                        {colEntries.map(([colKey, col]) => (
                          <td
                            key={colKey}
                            style={{
                              padding: '0.35rem 0.4rem',
                              borderBottom: '1px solid #f1f5f9',
                            }}
                          >
                            {col.type === 'date' ? (
                              <input
                                type="date"
                                value={row[colKey] ?? ''}
                                onChange={(e) => handleCellChange(rowIndex, colKey, col.type, e.target.value)}
                                style={cellInputStyle}
                              />
                            ) : col.type === 'number' ? (
                              <input
                                type="number"
                                step="any"
                                value={row[colKey] ?? 0}
                                onChange={(e) => handleCellChange(rowIndex, colKey, col.type, e.target.value)}
                                style={cellInputStyle}
                              />
                            ) : (
                              <input
                                type="text"
                                value={row[colKey] ?? ''}
                                onChange={(e) => handleCellChange(rowIndex, colKey, col.type, e.target.value)}
                                style={cellInputStyle}
                              />
                            )}
                          </td>
                        ))}
                        <td
                          style={{
                            padding: '0.35rem 0.3rem',
                            borderBottom: '1px solid #f1f5f9',
                            textAlign: 'center',
                          }}
                        >
                          <button
                            type="button"
                            onClick={() => handleDeleteRow(rowIndex)}
                            title="Видалити рядок"
                            style={{
                              background: 'none',
                              border: 'none',
                              color: '#ef4444',
                              cursor: 'pointer',
                              fontSize: '0.9rem',
                              padding: '0.2rem 0.35rem',
                            }}
                          >
                            ✕
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          ) : (
            <div>
              <textarea
                value={jsonText}
                onChange={(e) => setJsonText(e.target.value)}
                rows={12}
                spellCheck={false}
                style={{
                  width: '100%',
                  boxSizing: 'border-box',
                  fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace',
                  fontSize: '0.8rem',
                  padding: '0.6rem',
                  borderRadius: '6px',
                  border: `1px solid ${jsonError ? '#ef4444' : '#cbd5e1'}`,
                  background: '#f8fafc',
                  color: '#0f172a',
                  resize: 'vertical',
                }}
              />
              {jsonError && (
                <div
                  style={{
                    marginTop: '0.45rem',
                    fontSize: '0.8rem',
                    color: '#dc2626',
                  }}
                >
                  {jsonError}
                </div>
              )}
              <div style={{ marginTop: '0.55rem', display: 'flex', justifyContent: 'flex-end' }}>
                <button
                  type="button"
                  onClick={handleApplyJson}
                  style={{
                    padding: '0.4rem 0.85rem',
                    fontSize: '0.82rem',
                    fontWeight: 600,
                    borderRadius: '5px',
                    border: 'none',
                    background: '#2563eb',
                    color: '#ffffff',
                    cursor: 'pointer',
                  }}
                >
                  Застосувати JSON
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default PreviewDataEditor;

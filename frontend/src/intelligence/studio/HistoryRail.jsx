import { AnimatePresence, motion } from 'framer-motion';
import { relativeStamp } from './content';
import { IconClose, IconPlus, IconSearch } from './icons';
import { EASE } from './motion';

export default function HistoryRail({
  items,
  activeId,
  opening,
  loading,
  search,
  onSearch,
  onSelect,
  onNew,
  open,
  onClose,
  t,
  onExit,
}) {
  const query = String(search || '').trim().toLowerCase();
  const filtered = query
    ? items.filter((item) => String(item.title || '').toLowerCase().includes(query))
    : items;

  const body = (
    <>
      <div className="st-rail__head">
        <span className="st-rail__title">{t.history}</span>
        <button type="button" className="st-iconbtn st-iconbtn--soft" onClick={onNew} aria-label={t.newChat} title={t.newChat}>
          <IconPlus size={17} />
        </button>
      </div>
      <label className="st-rail__search">
        <IconSearch size={15} />
        <input
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          placeholder={t.search}
          aria-label={t.search}
          dir="auto"
        />
      </label>
      <div className="st-rail__list">
        {loading ? <p className="st-rail__note">{t.loadingHistory}</p> : null}
        {!loading && !items.length ? <p className="st-rail__note">{t.noHistory}</p> : null}
        {!loading && items.length > 0 && !filtered.length ? <p className="st-rail__note">{t.noMatch}</p> : null}
        {filtered.map((item) => (
          <button
            key={item.conversation_id}
            type="button"
            className={`st-rail__item ${item.conversation_id === activeId ? 'is-active' : ''}`}
            onClick={() => onSelect(item.conversation_id)}
            aria-current={item.conversation_id === activeId ? 'true' : undefined}
          >
            <span className="st-rail__item-title">{item.title || t.newChat}</span>
            <span className="st-rail__item-meta">
              {opening === item.conversation_id ? '…' : relativeStamp(item.updated_at || item.created_at, t.lang)}
            </span>
          </button>
        ))}
      </div>
      <button type="button" className="st-rail__exit" onClick={onExit}>
        {t.exitHint}
      </button>
    </>
  );

  return (
    <>
      <aside className="st-rail" data-enter="rail" aria-label={t.history}>
        {body}
      </aside>

      <AnimatePresence>
        {open ? (
          <motion.div
            className="st-rail-sheet"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
          >
            <motion.div
              className="st-rail-sheet__panel"
              initial={{ y: 28 }}
              animate={{ y: 0 }}
              exit={{ y: 28 }}
              transition={{ duration: 0.3, ease: EASE }}
            >
              <button type="button" className="st-iconbtn st-rail-sheet__close" onClick={onClose} aria-label={t.close}>
                <IconClose size={18} />
              </button>
              {body}
            </motion.div>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </>
  );
}

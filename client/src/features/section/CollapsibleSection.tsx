import { ChevronDown } from 'lucide-react';
import { useId, useState, type ReactNode } from 'react';

interface CollapsibleSectionProps {
  title: string;
  /** A control beside the heading, shown while the section is open */
  action?: ReactNode;
  children: ReactNode;
}

/** A section of the page under its heading, which opens and closes it. Every section starts closed, so the page opens
 *  as a short list of headings. */
export const CollapsibleSection = ({ title, action, children }: CollapsibleSectionProps) => {
  const [open, setOpen] = useState(false);
  const id = useId();

  return (
    <section className="mt-4" aria-labelledby={`${id}-heading`}>
      <div className="flex items-center justify-between gap-4">
        <h2 id={`${id}-heading`} className="min-w-0 flex-1 text-sm font-semibold uppercase tracking-wide text-gray-500 dark:text-gray-400">
          {/* The browser's own button style resets the case of its letters, so it's set again */}
          <button
            type="button"
            aria-expanded={open}
            aria-controls={`${id}-content`}
            onClick={() => setOpen(!open)}
            className="flex w-full items-center gap-2 rounded-md py-2 text-left uppercase hover:text-gray-700 dark:hover:text-gray-200 focus:outline-hidden focus-visible:ring-2 focus-visible:ring-blue-500"
          >
            <ChevronDown className={`h-4 w-4 shrink-0 transition-transform ${open ? '' : '-rotate-90'}`} aria-hidden />
            {title}
          </button>
        </h2>
        {open && action}
      </div>

      {/* Hidden rather than removed, so what was opened inside is still open when the section is */}
      <div id={`${id}-content`} hidden={!open} className="mt-1">
        {children}
      </div>
    </section>
  );
};

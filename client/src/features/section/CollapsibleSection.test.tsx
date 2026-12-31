import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { CollapsibleSection } from './CollapsibleSection';

describe('CollapsibleSection', () => {
  const html = renderToStaticMarkup(
    <CollapsibleSection title="Insights" action={<select aria-label="Period" />}>
      <p>Visits</p>
    </CollapsibleSection>
  );

  it('starts closed, its heading saying so', () => {
    expect(html).toContain('aria-expanded="false"');
    expect(html).toMatch(/<div id="[^"]+" hidden=""[^>]*><p>Visits<\/p>/);
  });

  it('keeps the control beside its heading for when it is open', () => {
    expect(html).not.toContain('Period');
  });
});

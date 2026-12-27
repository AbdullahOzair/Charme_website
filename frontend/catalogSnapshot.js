// Cloudflare Pages serves these files independently of the API. Build-time
// requests are anonymous and restricted to the two public catalog endpoints.
export function catalogSnapshot(api) {
  return {
    name: 'public-catalog-snapshot',
    apply: 'build',
    async generateBundle() {
      if (!api?.startsWith('https://')) return;
      const base = api.replace(/\/$/, '');
      await Promise.all(['products', 'assets'].map(async (name) => {
        try {
          const response = await fetch(base + '/catalog/' + (name === 'assets' ? 'assets/' : ''), {
            redirect: 'error', credentials: 'omit', signal: AbortSignal.timeout(80_000),
          });
          if (!response.ok || !response.headers.get('cache-control')?.startsWith('public,') ||
              !response.headers.get('content-type')?.includes('application/json')) throw new Error();
          const data = await response.json();
          const keys = name === 'assets' ? ['beads', 'chains', 'charms', 'materials', 'colors'] : ['results'];
          if (![...keys, 'categories'].every(key => Array.isArray(data[key]))) throw new Error();
          this.emitFile({
            type: 'asset', fileName: 'catalog-' + name + '.json',
            source: JSON.stringify({ api: base, time: Date.now(), data }),
          });
        } catch {
          this.warn('Public ' + name + ' snapshot unavailable. The storefront will use the live API.');
        }
      }));
    },
  };
}

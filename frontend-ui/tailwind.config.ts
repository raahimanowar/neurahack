import type { Config } from 'tailwindcss';

/** DESIGN.md §2 tokens exposed as Tailwind theme names. */
const config: Config = {
  content: [
    './app/**/*.{ts,tsx}',
    './components/**/*.{ts,tsx}',
    './lib/**/*.{ts,tsx}',
  ],
  theme: {
    extend: {
      colors: {
        bg: 'var(--bg)',
        surface: 'var(--surface)',
        'surface-2': 'var(--surface-2)',
        border: 'var(--border)',
        'border-strong': 'var(--border-strong)',
        text: 'var(--text)',
        'text-2': 'var(--text-2)',
        'text-3': 'var(--text-3)',
        accent: 'var(--accent)',
        'accent-bg': 'var(--accent-bg)',
        loss: 'var(--loss)',
        'loss-bg': 'var(--loss-bg)',
        stale: 'var(--stale)',
        'stale-bg': 'var(--stale-bg)',
        review: 'var(--review)',
        'review-bg': 'var(--review-bg)',
        artifact: 'var(--artifact)',
        'artifact-bg': 'var(--artifact-bg)',
        resolved: 'var(--resolved)',
        'resolved-bg': 'var(--resolved-bg)',
        'f-anomaly': 'var(--f-anomaly)',
        'f-hydraulic': 'var(--f-hydraulic)',
        'f-reports': 'var(--f-reports)',
        'f-impact': 'var(--f-impact)',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'ui-monospace', 'monospace'],
        bn: ['Noto Sans Bengali', 'Hind Siliguri', 'sans-serif'],
      },
      borderRadius: {
        DEFAULT: 'var(--radius)',
        lg: 'var(--radius-lg)',
      },
      fontSize: {
        '11': '11px',
        '12': '12px',
        '13': '13px',
      },
    },
  },
  plugins: [],
};

export default config;

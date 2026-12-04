import Console from '@/components/console';
import dataset from '@/data/ui_dataset.json';
import type { Dataset } from '@/types';

export default function Page() {
  // The pipeline-generated JSON is the single data source for every page.
  return <Console dataset={dataset as unknown as Dataset} />;
}

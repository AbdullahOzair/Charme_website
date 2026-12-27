import { useQuery } from '@tanstack/react-query';
import { assetsQuery } from '../services/catalog';

const empty = { categories: [], beads: [], chains: [], charms: [], materials: [], colors: [] };

export default function useJewelryAssets() {
  const { data, isPending, isError, refetch } = useQuery(assetsQuery);
  return {
    ...(data || empty), loading: isPending,
    error: isError && !data ? 'Unable to load jewelry. Please try again.' : null,
    refetch,
  };
}

/** Le serveur visé, à part de `api.ts` : le démarrage le lit avant d'avoir choisi sa langue, et n'importe aucun texte. */
export const API_BASE: string = import.meta.env?.VITE_BACKEND_ORIGIN ?? "http://localhost:8001";

export interface RosterPreviewRecord {
  batch: string;
  token: string;
  planHash?: string | null;
  rowCount?: number | null;
  expires?: number | null;
  questionId: string;
  confirmed?: boolean;
  confirmedAt?: number;
  savedAt?: number;
}
export function rememberRosterPreview(dir: string, who: {actor:string;session:string;account:string;agent?:string}, key: string,
  entry: RosterPreviewRecord): void;
export function readRosterPreview(dir: string, who: {actor:string;session:string;account:string;agent?:string}, key: string,
  batch: string): RosterPreviewRecord | null;
export function markRosterConfirmed(dir: string, who: {actor:string;session:string;account:string;agent?:string}, key: string,
  batch: string): boolean;
export function forgetRosterPreview(dir: string, who: {actor:string;session:string;account:string;agent?:string}, key: string,
  batch: string): boolean;

import { Spinner } from '../../components/Feedback';
import { DownloadIcon, FolderIcon, RotateIcon } from '../../components/Icons';
import type { DemoInfo, MatchDetail } from '../../types';
import { formatBytes, formatDateTime, formatInt } from '../../utils/format';

interface FilesTabProps {
  demo: DemoInfo | null;
  status: MatchDetail['status'];
  edlHref: string;
  onAnalyze: () => void;
  analyzing: boolean;
}

export function FilesTab({ demo, status, edlHref, onAnalyze, analyzing }: FilesTabProps) {
  return (
    <div className="files-wrap">
      <section className="files-card" aria-label="Arquivos da partida">
        <header className="files-head">
          <span className="files-ic">
            <FolderIcon size={17} />
          </span>
          <div>
            <div className="files-title">Demo</div>
            <div className="files-sub">Arquivo local usado na análise e na gravação dos clipes</div>
          </div>
        </header>

        {demo ? (
          <dl className="kv">
            <div className="kv-row">
              <dt>Arquivo</dt>
              <dd className="mono" title={demo.path ?? undefined}>
                {demo.path ?? '—'}
              </dd>
            </div>
            <div className="kv-row">
              <dt>Tamanho</dt>
              <dd>{formatBytes(demo.size_bytes)}</dd>
            </div>
            <div className="kv-row">
              <dt>Tickrate</dt>
              <dd>{demo.tickrate !== null && demo.tickrate !== undefined ? `${formatInt(demo.tickrate)} tick` : '—'}</dd>
            </div>
            <div className="kv-row">
              <dt>Baixada em</dt>
              <dd>{formatDateTime(demo.downloaded_at)}</dd>
            </div>
            <div className="kv-row">
              <dt>Status</dt>
              <dd>{status === 'rendered' ? 'Renderizada' : 'Disponível no servidor'}</dd>
            </div>
          </dl>
        ) : (
          <p className="muted">Nenhuma demo armazenada para esta partida.</p>
        )}

        <div className="files-actions">
          <a className="btn" href={edlHref} download title="Baixar o EDL (JSON) dos momentos selecionados">
            <DownloadIcon size={15} />
            Exportar EDL
          </a>
          <button
            type="button"
            className="btn"
            onClick={onAnalyze}
            disabled={analyzing}
            title="Rodar a análise novamente nesta demo"
          >
            {analyzing ? <Spinner size={14} /> : <RotateIcon size={14} />}
            {analyzing ? 'Iniciando…' : 'Reanalisar'}
          </button>
        </div>
        <p className="hint">
          O EDL (edit decision list) exporta os momentos selecionados na aba Highlights como um documento JSON,
          pronto para uso em editores externos. Reanalisar substitui os momentos detectados atuais.
        </p>
      </section>
    </div>
  );
}

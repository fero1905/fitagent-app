export class ApiError extends Error {
  constructor(public code: string, public status = 0, public fields: string[] = [],
    public retryAfterSeconds: number | null = null) {
    super(code);
  }
}

export function apiErrorText(error: unknown): string {
  if (!(error instanceof ApiError)) return 'İşlem tamamlanamadı. Tekrar dene.';
  switch (error.code) {
    case 'configuration': return 'Sunucu bağlantısı ayarlanmamış. Demo sorumlusuna bildir.';
    case 'network': return 'Sunucuya ulaşılamadı. Bilgilerin korundu; bağlantını kontrol edip tekrar dene.';
    case 'timeout': return 'Sunucu yanıtı gecikti. Bilgilerin korundu; tekrar dene.';
    case 'session_required':
    case 'invalid_session': return 'Oturumun geçersiz veya süresi dolmuş. Yeni oturum başlatabilirsin.';
    case 'storage': return 'Oturum bu cihazda saklanamadı. Tarayıcı veya cihaz depolama ayarlarını kontrol edip tekrar dene.';
    case 'session_server_changed': return 'Kayıtlı oturum farklı bir sunucuya ait. Demo sorumlusuna bildir.';
    case 'invalid_response': return 'Sunucudan geçersiz yanıt alındı. Tekrar dene.';
    case 'validation_error': return 'Sunucu bazı alanları kabul etmedi. İşaretli alanları kontrol et.';
    default: return 'İşlem tamamlanamadı. Tekrar dene.';
  }
}

export class ApiClient {
  constructor(private baseUrl: string | undefined, private timeoutMs = 10000,
    private transport: typeof fetch = (input, init) => globalThis.fetch(input, init)) {}

  get url(): string {
    try {
      // The deployed web app and its API share one address, so "/api" is enough there.
      const url = new URL(this.baseUrl ?? '', this.baseUrl?.startsWith('/') ? globalThis.location?.origin : undefined);
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) throw new Error();
      return url.href.replace(/\/$/, '');
    } catch { throw new ApiError('configuration'); }
  }

  async request(path: string, method = 'GET', token?: string, body?: unknown, timeoutMs = this.timeoutMs): Promise<unknown> {
    const url = `${this.url}${path}`;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await this.transport(url, {
        method, signal: controller.signal, credentials: 'omit',
        headers: {
          Accept: 'application/json', ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      });
      if (response.status === 204) return null;
      let data;
      try { data = await response.json(); }
      catch { throw new ApiError(controller.signal.aborted ? 'timeout' : 'invalid_response', response.status); }
      if (!response.ok) {
        const error = data?.error;
        throw new ApiError(typeof error?.code === 'string' ? error.code : 'server_error', response.status,
          Array.isArray(error?.fields) ? error.fields.map((x: { field?: unknown }) => String(x?.field ?? '').split('.')[0]) : [],
          Number(response.headers?.get('retry-after')) || null);
      }
      return data;
    } catch (error) {
      if (error instanceof ApiError) throw error;
      throw new ApiError(controller.signal.aborted ? 'timeout' : 'network');
    } finally { clearTimeout(timeout); }
  }
}

export const apiClient = new ApiClient(process.env.EXPO_PUBLIC_API_BASE_URL);

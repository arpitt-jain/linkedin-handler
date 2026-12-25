import { contextBridge, ipcRenderer } from "electron";

export interface PickedFileInfo {
  filePath: string;
  filename: string;
  sizeBytes: number;
}

const desktopApi = {
  request: <T = unknown>(endpoint: string, method: string = "GET", body?: unknown): Promise<T> =>
    ipcRenderer.invoke("api:request", { endpoint, method, body }),

  uploadBytes: <T = unknown>(
    endpoint: string,
    filename: string,
    bytes: Uint8Array,
    fields?: Record<string, string>
  ): Promise<T> =>
    ipcRenderer.invoke("api:uploadBytes", {
      endpoint,
      filename,
      bytes: Array.from(bytes),
      fields,
    }),

  uploadFilePath: <T = unknown>(
    endpoint: string,
    filePath: string,
    fields?: Record<string, string>
  ): Promise<T> =>
    ipcRenderer.invoke("api:uploadFilePath", { endpoint, filePath, fields }),

  pickFile: (
    title: string,
    filters: Array<{ name: string; extensions: string[] }>
  ): Promise<PickedFileInfo | null> => ipcRenderer.invoke("dialog:pickFile", { title, filters }),

  openExternal: (url: string): Promise<boolean> => ipcRenderer.invoke("shell:openExternal", url),
  focusWindow: (): Promise<boolean> => ipcRenderer.invoke("window:focus"),
};

contextBridge.exposeInMainWorld("desktopApi", desktopApi);

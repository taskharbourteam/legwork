export const api = {
  async get(path) {
    const res = await fetch(`/api${path}`);
    return this._handle(res);
  },
  async put(path, body) {
    const res = await fetch(`/api${path}`, {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    return this._handle(res);
  },
  async post(path, body) {
    const res = await fetch(`/api${path}`, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    return this._handle(res);
  },
  async patch(path, body) {
    const res = await fetch(`/api${path}`, {method: 'PATCH', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
    return this._handle(res);
  },
  async del(path) {
    const res = await fetch(`/api${path}`, {method: 'DELETE'});
    return this._handle(res);
  },
  async upload(path, formData) {
    const res = await fetch(`/api${path}`, {method: 'POST', body: formData});
    return this._handle(res);
  },
  async _handle(res) {
    const content = await res.json().catch(() => ({}));
    if (!res.ok) {
      const msg = content.detail || res.statusText;
      throw new Error(msg);
    }
    return content;
  }
};

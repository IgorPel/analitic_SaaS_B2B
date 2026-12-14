import axios from 'axios';

export const API_ORIGIN = (import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/+$/, '');

function attachAuthInterceptor(client) {
  client.interceptors.request.use(
    (config) => {
      const token = localStorage.getItem('access_token');
      const requestUrl = config.url || '';
      const isLoginOrRegister = requestUrl.includes('/auth/login') || requestUrl.includes('/auth/register');

      if (token && !isLoginOrRegister) {
        config.headers.Authorization = `Bearer ${token}`;
      }

      return config;
    },
    (error) => Promise.reject(error)
  );
  return client;
}

export const businessClient = attachAuthInterceptor(
  axios.create({
    baseURL: `${API_ORIGIN}/business`,
    headers: {
      'Content-Type': 'application/json',
    },
  })
);

export const analyticsClient = attachAuthInterceptor(
  axios.create({
    baseURL: `${API_ORIGIN}/analytics`,
    headers: {
      'Content-Type': 'application/json',
    },
  })
);

export const importersClient = attachAuthInterceptor(
  axios.create({
    baseURL: `${API_ORIGIN}/importers`,
    headers: {
      'Content-Type': 'application/json',
    },
  })
);

export default analyticsClient;

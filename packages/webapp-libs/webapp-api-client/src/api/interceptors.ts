import axios, { AxiosError, AxiosRequestConfig, AxiosResponse } from 'axios';
import { StatusCodes } from 'http-status-codes';

import { Emitter } from '../utils/eventEmitter';
import { AUTH_URL, refreshToken } from './auth';
import { ApiClientEvents, PendingRequest } from './types';

let pendingRequests: PendingRequest[] = [];

function delayRequest(request?: AxiosRequestConfig) {
  return new Promise((resolve, reject) => {
    pendingRequests.push({
      request,
      resolve,
      reject,
    });
  });
}

function getStoredAccessToken() {
  try {
    return localStorage.getItem('token');
  } catch {
    return null;
  }
}

function buildRetryRequest(request?: AxiosRequestConfig): AxiosRequestConfig {
  const token = getStoredAccessToken();

  if (!token && !request?.headers) {
    return { ...request, baseURL: '/' };
  }

  const headers: Record<string, unknown> = { ...request?.headers };
  for (const headerName of Object.keys(headers)) {
    if (headerName.toLowerCase() === 'authorization') {
      delete headers[headerName];
    }
  }
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  return { ...request, headers: headers as AxiosRequestConfig['headers'], baseURL: '/' };
}

type CreateRefreshTokenInterceptorProps = { emitter?: Emitter };
export const createRefreshTokenInterceptor = (props?: CreateRefreshTokenInterceptorProps) => ({
  onFulfilled: (response: AxiosResponse) => response,
  onRejected: async (error: AxiosError) => {
    const forceLogout = () => {
      props?.emitter?.dispatchEvent(ApiClientEvents.FORCE_LOGOUT_REQUESTED, {});
      return Promise.reject(error);
    };

    if (error.response?.status !== StatusCodes.UNAUTHORIZED) {
      return Promise.reject(error);
    }

    // Don't try to refresh tokens for auth-related endpoints
    // These should fail gracefully without triggering refresh loops
    if (error.config?.url === AUTH_URL.REFRESH_TOKEN || error.config?.url === AUTH_URL.LOGOUT) {
      return Promise.reject(error);
    }

    try {
      const isRequestQueueEmpty = pendingRequests.length === 0;
      const requestPromise = delayRequest(error.config);

      if (isRequestQueueEmpty) {
        await refreshToken();
        let shouldForceLogout = false;
        await Promise.all(
          pendingRequests.map(async ({ request, resolve, reject }: PendingRequest) => {
            try {
              resolve(await axios.request(buildRetryRequest(request)));
            } catch (e) {
              reject(e);
              if (axios.isAxiosError(e) && e.response?.status === StatusCodes.UNAUTHORIZED) {
                shouldForceLogout = true;
              }
            }
          })
        );
        pendingRequests = [];
        if (shouldForceLogout) {
          props?.emitter?.dispatchEvent(ApiClientEvents.FORCE_LOGOUT_REQUESTED, {});
        }
      }
      return requestPromise;
    } catch (ex) {
      pendingRequests = [];
      return forceLogout();
    }
  },
});

import axios, { AxiosError, AxiosHeaders, AxiosResponse, InternalAxiosRequestConfig, isAxiosError } from 'axios';
import { StatusCodes } from 'http-status-codes';

import { Emitter } from '../utils/eventEmitter';
import { AUTH_URL, refreshToken } from './auth';
import { ApiClientEvents, PendingRequest } from './types';

let pendingRequests: PendingRequest[] = [];

function delayRequest(request?: InternalAxiosRequestConfig) {
  return new Promise((resolve, reject) => {
    pendingRequests.push({
      request,
      resolve,
      reject,
    });
  });
}

type CreateRefreshTokenInterceptorProps = { emitter?: Emitter };
export const createRefreshTokenInterceptor = (props?: CreateRefreshTokenInterceptorProps) => ({
  onFulfilled: (response: AxiosResponse) => response,
  onRejected: async (error: AxiosError) => {
    const forceLogout = () => {
      props?.emitter?.dispatchEvent(ApiClientEvents.FORCE_LOGOUT_REQUESTED, {});
      return Promise.reject(error);
    };

    // The retry goes through the global axios instance, which has neither the client's request
    // interceptor nor this one: set the refreshed token here and end a 401 in a forced logout.
    const retryRequest = async (request?: InternalAxiosRequestConfig): Promise<AxiosResponse> => {
      const headers = new AxiosHeaders(request?.headers);
      const token = localStorage.getItem('token');
      if (token) {
        headers.set('Authorization', `Bearer ${token}`);
      }
      try {
        return await axios.request({ ...request, headers, baseURL: '/' });
      } catch (retryError) {
        if (isAxiosError(retryError) && retryError.response?.status === StatusCodes.UNAUTHORIZED) {
          props?.emitter?.dispatchEvent(ApiClientEvents.FORCE_LOGOUT_REQUESTED, {});
        }
        throw retryError;
      }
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
        for (const { request, resolve } of pendingRequests) {
          resolve(retryRequest(request));
        }
        pendingRequests = [];
      }
      return requestPromise;
    } catch (ex) {
      pendingRequests = [];
      return forceLogout();
    }
  },
});

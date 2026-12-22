import axios, { AxiosError, AxiosHeaders, AxiosResponse, InternalAxiosRequestConfig, isAxiosError } from 'axios';
import { StatusCodes } from 'http-status-codes';

import { Emitter } from '../utils/eventEmitter';
import { AUTH_URL, refreshToken } from './auth';
import { ApiClientEvents, PendingRequest } from './types';

let pendingRequests: PendingRequest[] = [];

function delayRequest(error: AxiosError) {
  return new Promise((resolve, reject) => {
    pendingRequests.push({
      request: error.config,
      resolve,
      reject: () => reject(error),
    });
  });
}

type CreateRefreshTokenInterceptorProps = { emitter?: Emitter };
export const createRefreshTokenInterceptor = (props?: CreateRefreshTokenInterceptorProps) => ({
  onFulfilled: (response: AxiosResponse) => response,
  onRejected: async (error: AxiosError) => {
    // Several retries can fail after one refresh: request the logout only once.
    const logout = { isRequested: false };
    const requestLogout = (): void => {
      if (logout.isRequested) {
        return;
      }
      logout.isRequested = true;
      props?.emitter?.dispatchEvent(ApiClientEvents.FORCE_LOGOUT_REQUESTED, {});
    };

    const forceLogout = () => {
      requestLogout();
      return Promise.reject(error);
    };

    // The retry goes through the global axios instance, which has neither the client's request
    // interceptor nor this one: set the refreshed token here and end a 401 in a forced logout.
    const retryRequest = async (request?: InternalAxiosRequestConfig, accessToken?: string): Promise<AxiosResponse> => {
      const headers = new AxiosHeaders(request?.headers);
      if (accessToken) {
        headers.set('Authorization', `Bearer ${accessToken}`);
      }
      try {
        return await axios.request({ ...request, headers, baseURL: '/' });
      } catch (retryError) {
        if (isAxiosError(retryError) && retryError.response?.status === StatusCodes.UNAUTHORIZED) {
          requestLogout();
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
      const requestPromise = delayRequest(error);

      if (isRequestQueueEmpty) {
        const tokens = await refreshToken();
        for (const { request, resolve } of pendingRequests) {
          resolve(retryRequest(request, tokens?.access));
        }
        pendingRequests = [];
      }
      return requestPromise;
    } catch (ex) {
      // The first request started the refresh and is rejected by forceLogout below.
      const [, ...waitingRequests] = pendingRequests;
      pendingRequests = [];
      for (const { reject } of waitingRequests) {
        reject();
      }
      return forceLogout();
    }
  },
});

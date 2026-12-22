import { ENV } from '@sb/webapp-core/config/env';
import axios, { AxiosError, AxiosHeaders, AxiosResponse, RawAxiosHeaders } from 'axios';
import { StatusCodes } from 'http-status-codes';

import { Emitter } from '../../utils/eventEmitter';
import { AUTH_URL } from '../auth';
import { client } from '../client';
import { apiURLs, validateStatus } from '../helpers';
import { createRefreshTokenInterceptor } from '../interceptors';
import { ApiClientEvents } from '../types';

const createAxiosError = (status: StatusCodes, headers?: RawAxiosHeaders): AxiosError =>
  new AxiosError(
    'Request failed',
    AxiosError.ERR_BAD_REQUEST,
    { url: AUTH_URL.ME, headers: new AxiosHeaders(headers) },
    undefined,
    { status } as AxiosResponse
  );

describe('api', () => {
  describe('validate status', () => {
    it('should return true for 200 statuses', () => {
      expect(validateStatus(200)).toBe(true);
      expect(validateStatus(201)).toBe(true);
      expect(validateStatus(202)).toBe(true);
    });

    it('should return true for 400 status', () => {
      expect(validateStatus(400)).toBe(true);
    });

    it('should return false for other statuses', () => {
      expect(validateStatus(100)).toBe(false);
      expect(validateStatus(300)).toBe(false);
      expect(validateStatus(301)).toBe(false);
      expect(validateStatus(401)).toBe(false);
      expect(validateStatus(402)).toBe(false);
      expect(validateStatus(404)).toBe(false);
      expect(validateStatus(500)).toBe(false);
    });
  });

  describe('createRefreshTokenInterceptor', () => {
    const interceptor = createRefreshTokenInterceptor();

    describe('onFulfilled', () => {
      it('should return response', () => {
        const response = { status: 200, data: { foo: 'bar' } } as AxiosResponse;
        expect(interceptor.onFulfilled(response)).toEqual(response);
      });
    });

    describe('onRejected', () => {
      describe('is rejected with status other than UNAUTHORIZED (401)', () => {
        it('should reject with same error', async () => {
          const error = createAxiosError(StatusCodes.INTERNAL_SERVER_ERROR);
          await expect(interceptor.onRejected(error)).rejects.toBe(error);
        });
      });

      describe('is rejected with UNAUTHORIZED (401) status', () => {
        let apiPostSpy: jest.SpyInstance, axiosRequestSpy: jest.SpyInstance;

        beforeEach(() => {
          apiPostSpy = jest.spyOn(client, 'post');
          axiosRequestSpy = jest.spyOn(axios, 'request');
        });

        afterEach(() => {
          apiPostSpy.mockRestore();
          axiosRequestSpy.mockRestore();
        });

        it('should call refresh token endpoint', async () => {
          axiosRequestSpy.mockResolvedValue({ status: StatusCodes.OK, data: { foo: 'result' } } as AxiosResponse);
          await interceptor.onRejected(createAxiosError(StatusCodes.UNAUTHORIZED));
          expect(apiPostSpy).toHaveBeenCalledWith(AUTH_URL.REFRESH_TOKEN, undefined);
        });

        describe('token refresh is successful', () => {
          it('should retry same request and return response', async () => {
            const requestResponse = { status: StatusCodes.OK, data: { foo: 'result' } } as AxiosResponse;
            axiosRequestSpy.mockResolvedValue(requestResponse);

            const res = await interceptor.onRejected(createAxiosError(StatusCodes.UNAUTHORIZED));
            expect(axiosRequestSpy).toHaveBeenCalledWith(expect.objectContaining({ url: AUTH_URL.ME, baseURL: '/' }));
            expect(res).toEqual(requestResponse);
          });
        });

        describe('token refresh fails', () => {
          it('should reject every queued request with its own error and request one forced logout', async () => {
            const emitter = new Emitter();
            const onForceLogout = jest.fn();
            emitter.addEventListener(ApiClientEvents.FORCE_LOGOUT_REQUESTED, onForceLogout);
            const { onRejected } = createRefreshTokenInterceptor({ emitter });
            const firstError = createAxiosError(StatusCodes.UNAUTHORIZED);
            const secondError = createAxiosError(StatusCodes.UNAUTHORIZED);
            apiPostSpy.mockRejectedValue(createAxiosError(StatusCodes.UNAUTHORIZED));

            await Promise.all([
              expect(onRejected(firstError)).rejects.toBe(firstError),
              expect(onRejected(secondError)).rejects.toBe(secondError),
            ]);
            expect(onForceLogout).toHaveBeenCalledTimes(1);
            expect(axiosRequestSpy).not.toHaveBeenCalled();
          });
        });

        describe('request was sent with an expired Bearer token and no cookie', () => {
          const expiredError = createAxiosError(StatusCodes.UNAUTHORIZED, { Authorization: 'Bearer expired-access' });

          beforeEach(() => {
            localStorage.setItem('token', 'expired-access');
            apiPostSpy.mockResolvedValue({ data: { access: 'new-access' } });
          });

          afterEach(() => {
            localStorage.clear();
          });

          it('should retry with the refreshed access token', async () => {
            axiosRequestSpy.mockResolvedValue({ status: StatusCodes.OK, data: {} } as AxiosResponse);

            await interceptor.onRejected(expiredError);

            const retryConfig = axiosRequestSpy.mock.calls[0][0];
            expect(retryConfig.headers.get('Authorization')).toBe('Bearer new-access');
            expect(expiredError.config?.headers.get('Authorization')).toBe('Bearer expired-access');
          });

          it('should retry with the refreshed access token when storage rejects the write', async () => {
            const setItemSpy = jest.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
              throw new Error('QuotaExceededError');
            });
            axiosRequestSpy.mockResolvedValue({ status: StatusCodes.OK, data: {} } as AxiosResponse);

            await interceptor.onRejected(expiredError);
            setItemSpy.mockRestore();

            const retryConfig = axiosRequestSpy.mock.calls[0][0];
            expect(retryConfig.headers.get('Authorization')).toBe('Bearer new-access');
          });

          it('should request a forced logout when the retry gets 401 too', async () => {
            const emitter = new Emitter();
            const onForceLogout = jest.fn();
            emitter.addEventListener(ApiClientEvents.FORCE_LOGOUT_REQUESTED, onForceLogout);
            const retryError = createAxiosError(StatusCodes.UNAUTHORIZED, { Authorization: 'Bearer new-access' });
            axiosRequestSpy.mockRejectedValue(retryError);

            await expect(createRefreshTokenInterceptor({ emitter }).onRejected(expiredError)).rejects.toBe(retryError);
            expect(onForceLogout).toHaveBeenCalledTimes(1);
          });

          it('should request one forced logout when several retries get 401', async () => {
            const emitter = new Emitter();
            const onForceLogout = jest.fn();
            emitter.addEventListener(ApiClientEvents.FORCE_LOGOUT_REQUESTED, onForceLogout);
            const { onRejected } = createRefreshTokenInterceptor({ emitter });
            const retryError = createAxiosError(StatusCodes.UNAUTHORIZED, { Authorization: 'Bearer new-access' });
            axiosRequestSpy.mockRejectedValue(retryError);

            await Promise.all([
              expect(onRejected(expiredError)).rejects.toBe(retryError),
              expect(onRejected(createAxiosError(StatusCodes.UNAUTHORIZED))).rejects.toBe(retryError),
            ]);
            expect(axiosRequestSpy).toHaveBeenCalledTimes(2);
            expect(onForceLogout).toHaveBeenCalledTimes(1);
          });
        });
      });
    });
  });

  describe('apiURLs', () => {
    const originalEnv = ENV.BASE_API_URL;

    beforeAll(() => {
      ENV.BASE_API_URL = 'https://api.example.com';
    });

    afterAll(() => {
      ENV.BASE_API_URL = originalEnv;
    });

    it('should return an object with joined URLs based on root and nestedRoutes arguments', () => {
      const nestedRoutes = {
        getUsers: '/users',
        getUserById: ({ id }: { id: string }) => `/users/${id}`,
      };

      const urls = apiURLs('api', nestedRoutes);
      expect(urls).toEqual({
        getUsers: `https://api.example.com/api/users/`,
        getUserById: expect.any(Function),
      });
    });

    it('returns object with urls with parameters', () => {
      const urls = apiURLs('/root', {
        get: ({ id }) => `/item/${id}`,
        post: '/item',
        put: ({ id }) => `/item/${id}`,
        delete: ({ id }) => `/item/${id}`,
      });

      expect(urls.get({ id: 1 })).toEqual('https://api.example.com/root/item/1/');
      expect(urls.post).toEqual('https://api.example.com/root/item/');
      expect(urls.put({ id: 1 })).toEqual('https://api.example.com/root/item/1/');
      expect(urls.delete({ id: 1 })).toEqual('https://api.example.com/root/item/1/');
    });
  });
});

import axios, { AxiosError, AxiosResponse } from 'axios';
import { StatusCodes } from 'http-status-codes';

import { Emitter } from '../../utils/eventEmitter';
import { AUTH_URL } from '../auth';
import { client } from '../client';
import { createRefreshTokenInterceptor } from '../interceptors';
import { ApiClientEvents } from '../types';

describe('createRefreshTokenInterceptor', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  afterEach(() => {
    jest.restoreAllMocks();
  });

  it('retries with the token stored by refresh instead of the expired Authorization header', async () => {
    localStorage.setItem('token', 'expired-token');
    localStorage.setItem('refresh_token', 'refresh-token');

    const apiPostSpy = jest.spyOn(client, 'post').mockResolvedValue({
      data: { access: 'fresh-token', refresh: 'fresh-refresh-token' },
    } as AxiosResponse);
    const axiosRequestSpy = jest.spyOn(axios, 'request').mockResolvedValue({
      status: StatusCodes.OK,
      data: { ok: true },
    } as AxiosResponse);
    const emitter = new Emitter();
    const forceLogoutListener = jest.fn();
    emitter.addEventListener(ApiClientEvents.FORCE_LOGOUT_REQUESTED, forceLogoutListener);

    const interceptor = createRefreshTokenInterceptor({ emitter });
    const error = {
      response: { status: StatusCodes.UNAUTHORIZED },
      config: {
        url: AUTH_URL.ME,
        headers: { Authorization: 'Bearer expired-token' },
      },
    };

    const response = await interceptor.onRejected(error as unknown as AxiosError);

    expect(apiPostSpy).toHaveBeenCalledWith(AUTH_URL.REFRESH_TOKEN, { refresh: 'refresh-token' });
    expect(response).toEqual({ status: StatusCodes.OK, data: { ok: true } });
    expect(axiosRequestSpy).toHaveBeenCalledTimes(1);
    expect(axiosRequestSpy.mock.calls[0][0]).toEqual(
      expect.objectContaining({
        url: AUTH_URL.ME,
        baseURL: '/',
        headers: expect.objectContaining({ Authorization: 'Bearer fresh-token' }),
      })
    );
    expect(axiosRequestSpy.mock.calls[0][0].headers).not.toHaveProperty('authorization');
    expect(forceLogoutListener).not.toHaveBeenCalled();
  });

  it('requests a forced logout when the retried request is still unauthorized', async () => {
    localStorage.setItem('token', 'expired-token');

    jest.spyOn(client, 'post').mockResolvedValue({
      data: { access: 'fresh-token' },
    } as AxiosResponse);
    const retryError = Object.assign(new Error('Unauthorized'), {
      isAxiosError: true,
      response: { status: StatusCodes.UNAUTHORIZED },
    });
    jest.spyOn(axios, 'request').mockRejectedValue(retryError);
    const emitter = new Emitter();
    const forceLogoutListener = jest.fn();
    emitter.addEventListener(ApiClientEvents.FORCE_LOGOUT_REQUESTED, forceLogoutListener);

    const interceptor = createRefreshTokenInterceptor({ emitter });
    const error = {
      response: { status: StatusCodes.UNAUTHORIZED },
      config: { url: AUTH_URL.ME, headers: { Authorization: 'Bearer expired-token' } },
    };

    await expect(interceptor.onRejected(error as unknown as AxiosError)).rejects.toBe(retryError);
    expect(forceLogoutListener).toHaveBeenCalledTimes(1);
  });
});

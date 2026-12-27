/**
 * Authentication Store (Zustand)
 */
import { create } from 'zustand';
import { persist } from 'zustand/middleware';
import { authService } from '../services/api';

async function authenticate(method, data, set) {
  set({ isLoading: true, error: null });
  try {
    const { data: { user, access, refresh } } = await authService[method](data);
    localStorage.setItem('access_token', access);
    localStorage.setItem('refresh_token', refresh);
    set({ user, accessToken: access, refreshToken: refresh, isAuthenticated: true });
    return { success: true };
  } catch (error) {
    const response = error.response;
    const detail = response?.data?.error;
    const fields = detail?.details || response?.data;
    const validation = method === 'register' && ['email', 'password', 'password_confirm', 'phone', 'first_name', 'last_name']
      .map(field => fields?.[field]?.[0]).find(value => typeof value === 'string');
    const message = response?.status === 429
      ? 'Please wait a moment before trying again.'
      : !response || response.status >= 500
      ? "We're having a little trouble connecting. Please try again shortly."
      : typeof detail === 'string' ? detail : validation || detail?.message || "We couldn't sign you in. Please try again.";
    set({ error: message });
    return { success: false, error: message, linkRequired: response?.data?.link_required };
  } finally {
    set({ isLoading: false });
  }
}

const useAuthStore = create(
  persist(
    (set) => ({
      user: null,
      accessToken: null,
      refreshToken: null,
      isAuthenticated: false,
      isLoading: false,
      error: null,

      login: (data) => authenticate('login', data, set),
      register: (data) => authenticate('register', data, set),
      google: (data) => authenticate('google', data, set),

      // Logout
      logout: async () => {
        const refreshToken = localStorage.getItem('refresh_token');
        try {
          if (refreshToken) {
            await authService.logout(refreshToken);
          }
        } catch (error) {
          console.error('Logout error:', error);
        } finally {
          localStorage.removeItem('access_token');
          localStorage.removeItem('refresh_token');
          set({
            user: null,
            accessToken: null,
            refreshToken: null,
            isAuthenticated: false,
          });
        }
      },

      // Fetch profile
      fetchProfile: async () => {
        try {
          const response = await authService.getProfile();
          set({ user: response.data });
        } catch (error) {
          console.error('Fetch profile error:', error);
        }
      },

      // Update profile
      updateProfile: async (profileData) => {
        const response = await authService.updateProfile(profileData);
        set({ user: response.data });
        return response.data;
      },

      // Clear error
      clearError: () => set({ error: null }),
    }),
    {
      name: 'auth-storage',
      partialize: (state) => ({
        user: state.user,
        accessToken: state.accessToken,
        refreshToken: state.refreshToken,
        isAuthenticated: state.isAuthenticated,
      }),
    }
  )
);

export { useAuthStore };
export default useAuthStore;


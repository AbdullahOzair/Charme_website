// frontend/src/services/designService.js
import api from './api';

/**
 * POST /api/v1/customization/save/
 * payload: { name, config_json, preview_image? }
 * Returns: { id, name, status, preview_image_url }
 */
export const saveDesign = async (payload) => {
  const form = new FormData();
  form.append('name', payload.name);
  form.append('config_json', JSON.stringify(payload.config_json));
  if (payload.preview_image) {
    const extension = payload.preview_image.type === 'image/webp' ? 'webp' : 'png';
    form.append('preview_image', payload.preview_image, 'preview.' + extension);
  }
  const response = await api.post('/customization/save/', form, { headers: { 'Content-Type': undefined } });
  return response.data;
};

/**
 * GET /api/v1/customization/saved/
 * Returns array of CustomDesign objects for the current user.
 */
export const getSavedDesigns = async () => {
  const response = await api.get('/customization/saved/');
  return response.data;
};

/**
 * POST /api/v1/cart/custom/
 * Adds a saved custom design to the cart.
 */
export const addToCart = async (designId, quantity = 1, replaceItemId) => {
  const response = await api.post('/cart/custom/', {
    custom_design_id: designId,
    replace_item_id: replaceItemId,
    quantity,
  });
  return response.data;
};

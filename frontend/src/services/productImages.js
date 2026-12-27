// Resize only public Cloudinary uploads. Keep the original image for zoom,
// local media and URLs that already contain an explicit transformation.
export function resized(src, width) {
  const prefix = /^https:\/\/res\.cloudinary\.com\/[\w-]+\/image\/upload\/(?=v\d+\/)/;
  return src?.replace(prefix, path => path + 'c_limit,w_' + width + ',f_auto,q_auto:good/');
}

export function responsiveImage(src, widths, sizes) {
  if (!src || resized(src, widths[0]) === src) return { src };
  return {
    src: resized(src, widths[1]),
    srcSet: widths.map(width => resized(src, width) + ' ' + width + 'w').join(', '),
    sizes,
  };
}

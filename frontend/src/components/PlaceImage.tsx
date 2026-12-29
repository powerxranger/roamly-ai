import React, { useEffect, useState } from 'react';
import clsx from 'clsx';
import { DestinationImage } from '../types';

interface PlaceImageProps {
  image: DestinationImage;
  className?: string;
  eager?: boolean;
}

/**
 * A destination photo with honest attribution. The image disappears quietly if
 * the file cannot be loaded, so a missing photo never leaves a broken card.
 */
export const PlaceImage: React.FC<PlaceImageProps> = ({
  image,
  className,
  eager = false,
}) => {
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    setFailed(false);
    setLoaded(false);
  }, [image.url]);

  if (failed) return null;

  const creditHref = image.creditUrl.startsWith('https://') ? image.creditUrl : '';

  return (
    <figure className={clsx('relative overflow-hidden bg-paper', className)}>
      <img
        src={image.url}
        alt={image.alt}
        loading={eager ? 'eager' : 'lazy'}
        decoding="async"
        onLoad={() => setLoaded(true)}
        onError={() => setFailed(true)}
        className={clsx(
          'h-full w-full object-cover transition-opacity duration-500',
          loaded ? 'opacity-100' : 'opacity-0'
        )}
      />

      {loaded && (
        <>
          <div
            aria-hidden="true"
            className="pointer-events-none absolute inset-0 bg-gradient-to-t from-ink/55 via-ink/5 to-transparent"
          />

          <figcaption className="absolute inset-x-3 bottom-3 flex flex-wrap items-center justify-between gap-2 text-[10px] font-semibold text-cream">
            <span className="max-w-[70%] truncate rounded-full border border-cream/25 bg-ink/45 px-2.5 py-1 backdrop-blur-sm">
              {image.alt}
            </span>

            {creditHref ? (
              <a
                href={creditHref}
                target="_blank"
                rel="noopener noreferrer"
                className="rounded-full border border-cream/25 bg-ink/45 px-2.5 py-1 backdrop-blur-sm transition hover:bg-ink/65"
              >
                Photo · {image.credit}
              </a>
            ) : (
              <span className="rounded-full border border-cream/25 bg-ink/45 px-2.5 py-1 backdrop-blur-sm">
                Photo · {image.credit}
              </span>
            )}
          </figcaption>
        </>
      )}
    </figure>
  );
};

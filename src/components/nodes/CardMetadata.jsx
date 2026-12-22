import React from 'react';
import { cardCategoryLabel, cardStatusLabel } from '../../utils/researchStatus.js';

export const CardMetadata = ({ category, status, fallbackCategory }) => {
  const categoryLabel = cardCategoryLabel(category, fallbackCategory);
  const statusLabel = cardStatusLabel(status, category);

  return (
    <div className="flex items-start justify-between gap-2 mb-2 font-sans text-[11px] leading-snug text-text-secondary">
      <span className="min-w-0 break-words" title={categoryLabel}>{categoryLabel}</span>
      {statusLabel && (
        <span className="max-w-[42%] shrink-0 break-words text-right text-[10px]" title={statusLabel}>
          {statusLabel}
        </span>
      )}
    </div>
  );
};

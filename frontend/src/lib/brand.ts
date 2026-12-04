// Build-time brand switch (VITE_BRAND). Default = the UoM concept; "ethans" = the Ethans × Hibilter webinar environment.
const ETHANS = import.meta.env.VITE_BRAND === 'ethans'

export const BRAND = ETHANS
  ? {
      key: 'ethans',
      partner: 'Ethans',
      partnerLogo: null as string | null,  // text wordmark until Ethans supplies a logo
      platform: 'AI Learning Platform',
      title: 'Ethans × Hibilter · AI Learning Platform',
      footer: 'Ethans × Hibilter · demonstration data only',
      account: 'Use your Ethans learner account.',
      notOfficial: 'Synthetic data for demonstration — not Ethans figures.',
      demoTag: 'Synthetic data — illustrative only',
    }
  : {
      key: 'uom',
      partner: 'University of Mauritius',
      partnerLogo: '/brand/uom.png' as string | null,
      platform: 'AI Learning Platform',
      title: 'UoM Learning · Virtual Faculty',
      footer: 'Hibilter × University of Mauritius · synthetic data only',
      account: 'Use your University account.',
      notOfficial: 'Synthetic data for demonstration — not official University of Mauritius figures.',
      demoTag: 'Synthetic data — not UoM statistics',
    }

document.title = BRAND.title

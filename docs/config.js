// Payment & contact configuration for `tofu`
window.TOFU_CONFIG = {
  brandName: "tofu",
  tagline: "Python MCP servers, leak-free tabular ML, and local RAG scripts",

  // Polar.sh checkout links (Card / Apple Pay -> VND bank payout via Stripe Connect Express)
  polarBundleCheckoutUrl: "https://buy.polar.sh/polar_cl_AjXi7lpIGbJ1VTDggXdHPZ5OZWksva72M1TLA2mSlFT",
  polarCustomGigUrl: "https://buy.polar.sh/polar_cl_OGqJePQIGKIhOEvMACKOmvuY7PaL06TFus7hT3cWwoH",

  // VietQR domestic bank transfer
  vietqr: {
    bankId: "VCB",
    accountNo: "1039918867",
    accountName: "TA VAN BANG",
    bundleAmountVnd: 199000,
    gigAmountVnd: 299000
  },

  wiseTransferNote: "Send via Wise or Remitly directly to the Vietnam NAPAS bank account below. Funds arrive in VND within minutes.",
  supportEmail: "tavanbang2005@gmail.com"
};

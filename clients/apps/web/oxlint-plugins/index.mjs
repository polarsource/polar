import noBrokenMdxLinks from './no-broken-mdx-links.mjs'
import noClassnameBox from './no-classname-box.mjs'
import noClassnameText from './no-classname-text.mjs'
import noExternalLinkComponent from './no-external-link-component.mjs'
import noFormStateRead from './no-form-state-read.mjs'
import noMerchantApiCallsInCustomerPortal from './no-merchant-api-calls-in-customer-portal.mjs'
import noMerchantQueriesInCustomerPortal from './no-merchant-queries-in-customer-portal.mjs'
import noNextImage from './no-next-image.mjs'
import noRawHtmlLayout from './no-raw-html-layout.mjs'
import noRedundantBoxDisplayFlex from './no-redundant-box-display-flex.mjs'
import noUnsanitizedToastDetail from './no-unsanitized-toast-detail.mjs'
import noStyleBox from './no-style-box.mjs'
import noStyleText from './no-style-text.mjs'
import requireCustomerPortalPage from './require-customer-portal-page.mjs'
import requireExternalLinkRel from './require-external-link-rel.mjs'

const polarPlugin = {
  meta: {
    name: 'polar',
  },
  rules: {
    'no-broken-mdx-links': noBrokenMdxLinks,
    'no-classname-box': noClassnameBox,
    'no-classname-text': noClassnameText,
    'no-external-link-component': noExternalLinkComponent,
    'no-form-state-read': noFormStateRead,
    'no-merchant-api-calls-in-customer-portal':
      noMerchantApiCallsInCustomerPortal,
    'no-merchant-queries-in-customer-portal': noMerchantQueriesInCustomerPortal,
    'no-next-image': noNextImage,
    'no-raw-html-layout': noRawHtmlLayout,
    'no-redundant-box-display-flex': noRedundantBoxDisplayFlex,
    'no-unsanitized-toast-detail': noUnsanitizedToastDetail,
    'no-style-box': noStyleBox,
    'no-style-text': noStyleText,
    'require-customer-portal-page': requireCustomerPortalPage,
    'require-external-link-rel': requireExternalLinkRel,
  },
}

export default polarPlugin

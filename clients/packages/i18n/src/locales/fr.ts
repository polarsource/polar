export default {
  checkout: {
    footer: {
      poweredBy: 'Propulsé par',
      merchantOfRecord:
        'Cette commande est traitée par notre revendeur en ligne et commerçant enregistré, Polar, qui gère également les demandes et les retours liés à la commande.',
      mandateSubscriptionTrial:
        "En cliquant sur \"{buttonLabel}\", vous autorisez Polar Software, Inc., notre revendeur en ligne et marchand officiel, à débiter votre moyen de paiement sélectionné du montant indiqué ci-dessus à la fin de votre période d'essai et à chaque date de facturation ultérieure jusqu'à votre résiliation, et vous acceptez les {buyerTermsLink}. Vous pouvez annuler à tout moment avant la fin de votre essai pour éviter d'être facturé.",
      mandateSubscription:
        'En cliquant sur "{buttonLabel}", vous autorisez Polar Software, Inc., notre revendeur en ligne et marchand officiel, à débiter immédiatement votre moyen de paiement sélectionné du montant indiqué ci-dessus et à débiter ce même montant à chaque date de facturation ultérieure jusqu\'à votre résiliation, et vous acceptez les {buyerTermsLink}.',
      buyerTermsLink: "Conditions d'achat",
      mandateOneTime:
        'En cliquant sur "{buttonLabel}", vous autorisez Polar Software, Inc., notre revendeur en ligne et marchand officiel, à prélever le montant indiqué ci-dessus sur le moyen de paiement sélectionné, et vous acceptez les {buyerTermsLink}. Il s\'agit d\'un paiement unique.',
      mandateSubscriptionTrialDiscounted:
        'En cliquant sur « {buttonLabel} », vous autorisez Polar Software, Inc., notre revendeur en ligne et commerçant officiel, à débiter le moyen de paiement sélectionné du montant réduit indiqué ci-dessus à la fin de votre période d’essai, puis du prix normal à chaque date de facturation après la fin de votre réduction, jusqu’à résiliation, et acceptez les {buyerTermsLink}. Vous pouvez résilier à tout moment avant la fin de votre essai afin d’éviter d’être facturé.',
      mandateSubscriptionDiscounted:
        'En cliquant sur « {buttonLabel} », vous autorisez Polar Software, Inc., notre revendeur en ligne et commerçant officiel, à débiter immédiatement le moyen de paiement sélectionné du montant réduit indiqué ci-dessus, puis du prix normal à chaque date de facturation après la fin de votre réduction, jusqu’à résiliation, et acceptez les {buyerTermsLink}.',
    },
    form: {
      email: 'E-mail',
      cardholderName: 'Nom du titulaire de la carte',
      purchasingAsBusiness: "J'achète en tant qu'entreprise",
      businessName: "Nom de l'entreprise",
      billingAddress: {
        label: 'Adresse de facturation',
        postalCode: 'Code postal',
        city: 'Ville',
        country: 'Pays',
        state: 'État',
        province: 'Province',
        stateProvince: 'État / Province',
        line1: 'Adresse',
        line2: "Complément d'adresse",
      },
      taxId: 'Numéro de TVA intracommunautaire',
      discountCode: 'Code de réduction',
      optional: 'Facultatif',
      apply: 'Valider',
      fieldRequired: 'Ce champ est obligatoire',
      billingDetails: "Informations sur l'entreprise",
      addDiscountCode: 'Ajouter un code de réduction',
    },
    pricing: {
      subtotal: 'Sous-total',
      taxableAmount: 'Total HT',
      taxes: 'TVA',
      free: 'Gratuit',
      payWhatYouWant: 'Payez ce que vous voulez',
      total: 'Total',
      additionalMeteredUsage: "Facturation à l'usage",
      dueToday: 'À payer aujourd’hui',
      discount: {
        until: "Jusqu'au {date}",
      },
      everyInterval: {
        day: {
          '=1': 'Quotidien',
          other: 'Tous les # jours',
          '=2': 'Tous les deux jours',
          _mode: 'plural',
        },
        week: {
          '=1': 'Hebdomadaire',
          other: 'Toutes les # semaines',
          '=2': 'Toutes les deux semaines',
          _mode: 'plural',
        },
        month: {
          '=1': 'Mensuel',
          other: 'Tous les # mois',
          '=2': 'Tous les deux mois',
          _mode: 'plural',
        },
        year: {
          '=1': 'Annuel',
          other: 'Tous les # ans',
          '=2': 'Tous les deux ans',
          _mode: 'plural',
        },
      },
      perSeat: 'par siège',
      seats: {
        label: 'Sièges',
        numberOfSeats: 'Nombre de sièges',
        count: {
          '=1': '# siège',
          one: '# siège',
          other: '# sièges',
          _mode: 'plural',
        },
        range: '{min} - {max} sièges',
        minimum: 'Minimum {min} sièges',
        maximum: 'Maximum {max} sièges',
        updateFailed: 'Échec de la mise à jour des sièges',
        included: {
          '=1': 'Un siège inclus',
          one: '# siège inclus',
          other: '# sièges inclus',
          _mode: 'plural',
        },
      },
      inclTax: 'TVA (incluse)',
      basePrice: 'Prix de base',
      perUnit: 'par {unitLabel}',
      units: {
        label: '{unitLabelPlural}',
        numberOfUnits: 'Nombre de {unitLabelPlural}',
        count: {
          '=1': '# {unitLabel}',
          other: '# {unitLabelPlural}',
          _mode: 'plural',
        },
        updateFailed: 'Impossible de mettre à jour les unités',
        range: '{min} - {max} {unitLabelPlural}',
        minimum: 'Minimum {min} {unitLabelPlural}',
        maximum: 'Maximum {max} {unitLabelPlural}',
      },
      meteredChargesMayApply:
        'Des frais supplémentaires au compteur peuvent s’appliquer',
      meteredIncluded: '{units} inclus',
      meterUnits: {
        token: 'jetons',
        scalar: 'unités',
      },
      firstPayment: 'Premier paiement',
      totalAfterTrial: 'Total après essai',
      tiers: {
        from: 'À partir de',
        range: '{from}–{to}',
        andAbove: '{from}+',
        volumeExplainer:
          'Toute la consommation est facturée au tarif correspondant à la tranche dans laquelle elle se situe',
      },
    },
    trial: {
      hero: {
        free: {
          day: {
            '=1': '# jour gratuit',
            one: '# jour gratuit',
            other: '# jours gratuits',
            _mode: 'plural',
          },
          month: {
            '=1': '# mois gratuit',
            one: '# mois gratuit',
            other: '# mois gratuits',
            _mode: 'plural',
          },
          year: {
            '=1': '# an gratuit',
            one: '# an gratuit',
            other: '# ans gratuits',
            _mode: 'plural',
          },
        },
        intervalSuffix: {
          day: '/jour',
          week: '/semaine',
          month: '/mois',
          year: '/an',
        },
        then: 'Puis',
        startingDate: 'à partir du {date}',
        freeUntil: 'Gratuit jusqu’au {date}',
      },
    },
    pwywForm: {
      label: 'Définissez un prix juste',
      minimum: '{amount} minimum',
      amountMinimum: "Le montant doit être d'au moins {min}",
      amountFreeOrMinimum: 'Le montant doit être {zero} ou au moins {min}',
    },
    productSwitcher: {
      billedRecurring: 'Facturé {frequency}',
      oneTimePurchase: 'Achat unique',
      fromPrefix: 'À partir de',
    },
    benefits: {
      granting: 'Activation des avantages...',
      requestNewInvite: 'Demander une nouvelle invitation',
      retryIn: {
        '=1': 'Réessayer dans # seconde',
        one: 'Réessayer dans # seconde',
        other: 'Réessayer dans # secondes',
        _mode: 'plural',
      },
      connectNewAccount: 'Connecter un nouveau compte',
      requestMyInvite: 'Demander mon invitation',
      github: {
        connect: 'Connecter un compte GitHub',
        goTo: 'Accéder à {repository}',
        selectAccount: 'Sélectionner un compte GitHub',
      },
      discord: {
        connect: 'Connecter un compte Discord',
        open: 'Ouvrir Discord',
        selectAccount: 'Sélectionner un compte Discord',
      },
      licenseKey: {
        copy: 'Copier',
        copiedToClipboard: 'Copié dans le presse-papiers',
        copiedToClipboardDescription:
          'La clé de licence a été copiée dans le presse-papiers',
        loading: 'Chargement...',
        status: 'Statut',
        statusGranted: 'Accordé',
        statusRevoked: 'Révoqué',
        statusDisabled: 'Désactivé',
        usage: 'Utilisation',
        validations: 'Validations',
        validatedAt: 'Validé le',
        neverValidated: 'Jamais validé',
        expiryDate: "Date d'expiration",
        noExpiry: "Pas d'expiration",
        activations: 'Activations',
        activationDeleted: 'Activation de la clé de licence supprimée',
        activationDeletedDescription: 'Activation supprimée avec succès',
        activationDeactivationFailed:
          "Échec de la désactivation de l'activation",
        copyFailed: 'Échec de la copie',
      },
      slackSharedChannel: {
        connected: 'Connecté à votre espace de travail Slack.',
        connectedChannel:
          'Connecté à votre espace de travail Slack dans le canal {channel}.',
        inviteSent: 'Invitation envoyée à {email}.',
        channel: 'Canal : {channel}.',
        openLinkToAccept: 'Ouvrez le lien pour accepter dans Slack.',
        acceptFromEmail:
          "Acceptez-la depuis l'e-mail d'invitation ou vos demandes Slack Connect.",
        openInvite: "Ouvrir l'invitation Slack",
        provisioning:
          'Configuration de votre canal Slack pour {email}... Vous devriez recevoir une invitation dans votre boîte de réception sous peu.',
        setupFailed:
          "Nous n'avons pas pu configurer votre canal Slack avec {email}. Vérifiez l'adresse e-mail et réessayez, ou contactez le vendeur si le problème persiste.",
        enterEmail:
          "Saisissez l'adresse e-mail d'un administrateur de votre espace de travail Slack. Il recevra une invitation Slack Connect pour un canal privé.",
        emailPlaceholder: 'slack-admin@yourcompany.com',
        tryAgain: 'Réessayer',
        requestInvite: 'Demander une invitation Slack',
      },
      downloadables: {
        sessionExpiredTitle: 'Votre session a expiré',
        sessionExpiredDescription:
          'Reconnectez-vous pour télécharger vos fichiers.',
        signInAgain: 'Se reconnecter',
      },
    },
    confirmation: {
      confirmPayment: 'Confirmer le paiement',
      processingTitle: 'Nous traitons votre commande',
      failedTitle:
        'Un problème est survenu lors du traitement de votre commande',
      processingDescription:
        'Veuillez patienter pendant que nous confirmons votre paiement.',
      failedDescription: 'Veuillez réessayer ou contacter le support.',
      successTitle: 'Merci pour votre commande !',
      successDescription: 'Vous avez désormais accès à {product}.',
      completeInPayingApp:
        "Terminez l'authentification dans l'application que vous avez utilisée pour le paiement.",
      accessPurchase: 'Accéder à votre achat',
    },
    loading: {
      processingOrder: 'Traitement de la commande...',
      processingPayment: 'Traitement du paiement',
      paymentSuccessful: 'Paiement réussi ! Préparation de vos produits...',
      confirmationTokenFailed:
        'Échec de la création du jeton de confirmation, veuillez réessayer plus tard.',
      paymentNotCompleted:
        'Le paiement n’a pas été effectué. Veuillez réessayer.',
      paymentFormNotLoaded:
        'Le formulaire de paiement n’a pas pu se charger. Veuillez actualiser la page et réessayer.',
      confirmFailed: 'Une erreur est survenue, veuillez réessayer.',
    },
    cta: {
      startTrial: "Commencer l'essai",
      subscribeNow: "S'abonner maintenant",
      payNow: 'Payer maintenant',
      getFree: 'Obtenir gratuitement',
      paymentsUnavailable: 'Les paiements sont actuellement indisponibles',
    },
    productDescription: {
      readMore: 'Lire la suite',
    },
    trialUnavailable: {
      title: 'Aucun essai gratuit pour cet achat',
      description:
        "Vous avez déjà utilisé un essai gratuit pour ce produit, vous serez donc facturé aujourd'hui. Continuez ci-dessous pour finaliser votre achat.",
    },
    orderSummary: 'Récapitulatif de commande',
  },
  intervals: {
    short: {
      day: {
        '=1': 'j',
        other: '# j',
        _mode: 'plural',
      },
      week: {
        '=1': 'sem',
        other: '# sem',
        _mode: 'plural',
      },
      month: {
        '=1': 'mois',
        other: '# mois',
        _mode: 'plural',
      },
      year: {
        '=1': 'an',
        one: '# an',
        other: '# ans',
        _mode: 'plural',
      },
    },
  },
  benefitTypes: {
    custom: 'Personnalisé',
    license_keys: 'Clés de licence',
    github_repository: 'Accès au dépôt GitHub',
    discord: 'Invitation Discord',
    downloadables: 'Fichiers',
    meter_credit: 'Crédits prépayés',
    feature_flag: 'Accès à une fonctionnalité',
    slack_shared_channel: 'Canal Slack partagé',
  },
  embedPaymentMethod: {
    title: 'Ajouter un moyen de paiement',
    close: 'Fermer',
    submit: 'Ajouter un moyen de paiement',
    processing: 'Ajout du moyen de paiement…',
    fallbackError: 'Une erreur s’est produite. Veuillez réessayer.',
    errors: {
      invalidRequest: 'Paramètres obligatoires manquants.',
      unauthorized: 'La session a expiré.',
      processingFailed:
        'Impossible de traiter le moyen de paiement. Veuillez réessayer.',
      unknown: 'Une erreur s’est produite.',
    },
  },
} as const

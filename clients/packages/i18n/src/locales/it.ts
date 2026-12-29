export default {
  checkout: {
    footer: {
      poweredBy: 'Powered by',
      merchantOfRecord:
        'Questo ordine è elaborato dal nostro rivenditore online e Merchant of Record, Polar, che gestisce anche le richieste relative agli ordini e i resi.',
      mandateSubscriptionTrial:
        "Facendo clic su \"{buttonLabel}\", autorizzi Polar Software, Inc., il nostro rivenditore online e merchant of record, ad addebitare sul metodo di pagamento selezionato l'importo indicato sopra al termine del periodo di prova e in ogni successiva data di fatturazione fino all'annullamento, e accetti i {buyerTermsLink}. Puoi annullare in qualsiasi momento prima della fine del periodo di prova per evitare l'addebito.",
      mandateSubscription:
        'Facendo clic su "{buttonLabel}", autorizzi Polar Software, Inc., il nostro rivenditore online e merchant of record, ad addebitare immediatamente sul metodo di pagamento selezionato l\'importo indicato sopra e ad addebitare lo stesso importo in ogni successiva data di fatturazione fino all\'annullamento, e accetti i {buyerTermsLink}.',
      buyerTermsLink: 'Termini di acquisto',
      mandateOneTime:
        'Cliccando su "{buttonLabel}", autorizzi Polar Software, Inc., il nostro rivenditore online e merchant of record, ad addebitare l\'importo sopra indicato sul metodo di pagamento selezionato e accetti i {buyerTermsLink}. Questo è un addebito unico.',
      mandateSubscriptionTrialDiscounted:
        'Facendo clic su "{buttonLabel}", autorizzi Polar Software, Inc., il nostro rivenditore online e merchant of record, ad addebitare sul metodo di pagamento selezionato l\'importo scontato indicato sopra al termine del periodo di prova e il prezzo normale a ogni data di fatturazione dopo la scadenza dello sconto, fino alla cancellazione, e accetti i {buyerTermsLink}. Puoi annullare in qualsiasi momento prima della fine del periodo di prova per evitare l\'addebito.',
      mandateSubscriptionDiscounted:
        'Facendo clic su "{buttonLabel}", autorizzi Polar Software, Inc., il nostro rivenditore online e merchant of record, ad addebitare immediatamente sul metodo di pagamento selezionato l\'importo scontato indicato sopra e il prezzo normale a ogni data di fatturazione dopo la scadenza dello sconto, fino alla cancellazione, e accetti i {buyerTermsLink}.',
    },
    form: {
      email: 'Email',
      cardholderName: 'Intestatario della carta',
      purchasingAsBusiness: 'Acquisto come azienda',
      businessName: 'Ragione sociale',
      billingAddress: {
        label: 'Indirizzo di fatturazione',
        line1: 'Indirizzo e numero civico',
        line2: 'Interno, scala, piano, ecc.',
        postalCode: 'CAP',
        city: 'Città',
        country: 'Paese',
        state: 'Stato',
        province: 'Provincia',
        stateProvince: 'Stato / Provincia',
      },
      taxId: 'Partita IVA / Codice Fiscale',
      discountCode: 'Codice sconto',
      optional: 'Opzionale',
      apply: 'Applica',
      fieldRequired: 'Questo campo è obbligatorio',
      billingDetails: 'Dati aziendali',
      addDiscountCode: 'Aggiungi codice sconto',
    },
    pricing: {
      subtotal: 'Subtotale',
      taxableAmount: 'Importo imponibile',
      taxes: 'IVA',
      free: 'Gratis',
      payWhatYouWant: 'Paga quanto vuoi',
      total: 'Totale',
      everyInterval: {
        day: {
          '=1': 'Giornaliero',
          '=2': 'Ogni 2 giorni',
          other: 'Ogni # giorni',
          _mode: 'plural',
        },
        week: {
          '=1': 'Settimanale',
          '=2': 'Ogni 2 settimane',
          other: 'Ogni # settimane',
          _mode: 'plural',
        },
        month: {
          '=1': 'Mensile',
          '=2': 'Ogni 2 mesi',
          other: 'Ogni # mesi',
          _mode: 'plural',
        },
        year: {
          '=1': 'Annuale',
          '=2': 'Ogni 2 anni',
          other: 'Ogni # anni',
          _mode: 'plural',
        },
      },
      additionalMeteredUsage: 'Utilizzo aggiuntivo a consumo',
      dueToday: 'Da pagare oggi',
      discount: {
        until: 'Fino al {date}',
      },
      perSeat: 'per postazione',
      seats: {
        label: 'Postazioni',
        numberOfSeats: 'Numero di postazioni',
        count: {
          '=1': '# postazione',
          other: '# postazioni',
          _mode: 'plural',
        },
        range: '{min} - {max} postazioni',
        minimum: 'Minimo {min} postazioni',
        maximum: 'Massimo {max} postazioni',
        updateFailed: 'Impossibile aggiornare le postazioni',
        included: {
          '=1': 'Una postazione inclusa',
          other: '# postazioni incluse',
          _mode: 'plural',
        },
      },
      inclTax: 'IVA (inclusa)',
      basePrice: 'Prezzo base',
      perUnit: 'per {unitLabel}',
      units: {
        label: '{unitLabelPlural}',
        numberOfUnits: 'Numero di {unitLabelPlural}',
        count: {
          '=1': '# {unitLabel}',
          other: '# {unitLabelPlural}',
          _mode: 'plural',
        },
        updateFailed: 'Impossibile aggiornare le unità',
        range: '{min} - {max} {unitLabelPlural}',
        minimum: 'Minimo {min} {unitLabelPlural}',
        maximum: 'Massimo {max} {unitLabelPlural}',
      },
      meteredChargesMayApply:
        'Potrebbero essere applicati costi aggiuntivi a consumo',
      meteredIncluded: 'Inclusi {units}',
      meterUnits: {
        token: 'token',
        scalar: 'unità',
      },
      firstPayment: 'Primo pagamento',
      totalAfterTrial: 'Totale dopo la prova',
      tiers: {
        from: 'Da',
        range: '{from}–{to}',
        andAbove: '{from}+',
        volumeExplainer:
          "Tutto l'utilizzo viene addebitato alla tariffa dell'intervallo in cui rientra",
      },
    },
    trial: {
      hero: {
        free: {
          day: {
            '=1': '# giorno gratis',
            other: '# giorni gratis',
            _mode: 'plural',
          },
          month: {
            '=1': '# mese gratis',
            other: '# mesi gratis',
            _mode: 'plural',
          },
          year: {
            '=1': '# anno gratis',
            other: '# anni gratis',
            _mode: 'plural',
          },
        },
        intervalSuffix: {
          day: '/giorno',
          week: '/settimana',
          month: '/mese',
          year: '/anno',
        },
        then: 'Poi',
        startingDate: 'a partire dal {date}',
        freeUntil: 'Gratis fino al {date}',
      },
    },
    pwywForm: {
      label: 'Scegli un prezzo equo',
      minimum: 'Minimo {amount}',
      amountMinimum: "L'importo deve essere almeno {min}",
      amountFreeOrMinimum: "L'importo deve essere {zero} o almeno {min}",
    },
    productSwitcher: {
      billedRecurring: 'Fatturazione {frequency}',
      oneTimePurchase: 'Acquisto una tantum',
      fromPrefix: 'Da',
    },
    benefits: {
      granting: 'Assegnazione vantaggi in corso...',
      requestNewInvite: 'Richiedi nuovo invito',
      retryIn: {
        '=1': 'Riprova tra # secondo',
        other: 'Riprova tra # secondi',
        _mode: 'plural',
      },
      connectNewAccount: 'Collega nuovo account',
      requestMyInvite: 'Richiedi il mio invito',
      github: {
        connect: 'Collega account GitHub',
        goTo: 'Vai a {repository}',
        selectAccount: 'Seleziona un account GitHub',
      },
      discord: {
        connect: 'Collega account Discord',
        open: 'Apri Discord',
        selectAccount: 'Seleziona un account Discord',
      },
      licenseKey: {
        copy: 'Copia',
        copiedToClipboard: 'Copiato negli appunti',
        copiedToClipboardDescription:
          'La chiave di licenza è stata copiata negli appunti',
        loading: 'Caricamento...',
        status: 'Stato',
        statusGranted: 'Assegnata',
        statusRevoked: 'Revocata',
        statusDisabled: 'Disabilitata',
        usage: 'Utilizzo',
        validations: 'Convalide',
        validatedAt: 'Convalidata il',
        neverValidated: 'Mai convalidata',
        expiryDate: 'Data di scadenza',
        noExpiry: 'Nessuna scadenza',
        activations: 'Attivazioni',
        activationDeleted: 'Attivazione chiave di licenza eliminata',
        activationDeletedDescription: 'Attivazione eliminata con successo',
        activationDeactivationFailed: 'Disattivazione fallita',
        copyFailed: 'Copia non riuscita',
      },
      slackSharedChannel: {
        connected: 'Connesso al tuo workspace Slack.',
        connectedChannel:
          'Connesso al tuo workspace Slack nel canale {channel}.',
        inviteSent: 'Invito inviato a {email}.',
        channel: 'Canale: {channel}.',
        openLinkToAccept: 'Apri il link per accettare in Slack.',
        acceptFromEmail:
          "Accettalo dall'email di invito o dalle richieste di Slack Connect.",
        openInvite: 'Apri invito Slack',
        provisioning:
          'Configurazione del canale Slack per {email} in corso... Dovresti ricevere a breve un invito nella tua casella di posta.',
        setupFailed:
          "Non siamo riusciti a configurare il tuo canale Slack con {email}. Controlla l'email e riprova, oppure contatta il venditore se il problema persiste.",
        enterEmail:
          "Inserisci l'email di un amministratore del tuo workspace Slack. Riceverà un invito Slack Connect per un canale privato.",
        emailPlaceholder: 'slack-admin@yourcompany.com',
        tryAgain: 'Riprova',
        requestInvite: 'Richiedi invito Slack',
      },
      downloadables: {
        sessionExpiredTitle: 'La tua sessione è scaduta',
        sessionExpiredDescription: 'Accedi di nuovo per scaricare i tuoi file.',
        signInAgain: 'Accedi di nuovo',
      },
    },
    confirmation: {
      confirmPayment: 'Conferma pagamento',
      processingTitle: 'Stiamo elaborando il tuo ordine',
      failedTitle:
        "Si è verificato un problema durante l'elaborazione dell'ordine",
      processingDescription: 'Attendi mentre confermiamo il pagamento.',
      failedDescription: "Riprova o contatta l'assistenza.",
      successTitle: 'Grazie per il tuo ordine!',
      successDescription: 'Ora hai accesso a {product}.',
      completeInPayingApp:
        "Completa l'autenticazione nell'app che hai usato per pagare.",
      accessPurchase: 'Accedi al tuo acquisto',
    },
    loading: {
      processingOrder: 'Elaborazione ordine...',
      processingPayment: 'Elaborazione pagamento',
      paymentSuccessful:
        'Pagamento riuscito! Preparazione dei prodotti in corso...',
      confirmationTokenFailed:
        'Impossibile creare il token di conferma, riprova più tardi.',
      paymentNotCompleted: 'Il pagamento non è stato completato. Riprova.',
      paymentFormNotLoaded:
        'Impossibile caricare il modulo di pagamento. Aggiorna la pagina e riprova.',
      confirmFailed: 'Si è verificato un errore, riprova.',
    },
    cta: {
      startTrial: 'Inizia la prova',
      subscribeNow: 'Abbonati ora',
      payNow: 'Paga ora',
      getFree: 'Ottieni gratis',
      paymentsUnavailable: 'Pagamenti attualmente non disponibili',
    },
    productDescription: {
      readMore: 'Leggi di più',
    },
    trialUnavailable: {
      title: 'Nessuna prova gratuita per questo acquisto',
      description:
        "Hai già utilizzato una prova gratuita per questo prodotto, quindi ti verrà addebitato oggi. Continua qui sotto per completare l'acquisto.",
    },
    orderSummary: 'Riepilogo ordine',
  },
  intervals: {
    short: {
      day: {
        '=1': 'g',
        other: '# giorni',
        _mode: 'plural',
      },
      week: {
        '=1': 'sett',
        other: '# settimane',
        _mode: 'plural',
      },
      month: {
        '=1': 'mese',
        other: '# mesi',
        _mode: 'plural',
      },
      year: {
        '=1': 'anno',
        other: '# anni',
        _mode: 'plural',
      },
    },
  },
  benefitTypes: {
    custom: 'Personalizzato',
    license_keys: 'Chiavi di licenza',
    github_repository: 'Accesso repository GitHub',
    discord: 'Invito Discord',
    downloadables: 'File scaricabili',
    meter_credit: 'Crediti a consumo',
    feature_flag: 'Feature flag',
    slack_shared_channel: 'Canale Slack condiviso',
  },
  embedPaymentMethod: {
    title: 'Aggiungi metodo di pagamento',
    close: 'Chiudi',
    submit: 'Aggiungi metodo di pagamento',
    processing: 'Aggiunta del metodo di pagamento…',
    fallbackError: 'Si è verificato un problema. Riprova.',
    errors: {
      invalidRequest: 'Parametri obbligatori mancanti.',
      unauthorized: 'Sessione scaduta.',
      processingFailed:
        'Impossibile elaborare il metodo di pagamento. Riprova.',
      unknown: 'Si è verificato un problema.',
    },
  },
} as const

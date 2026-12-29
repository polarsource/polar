export default {
  checkout: {
    footer: {
      poweredBy: 'Desenvolvido por',
      merchantOfRecord:
        'Este pedido é processado pela Polar, nossa parceira de vendas online, responsável pela cobrança, suporte ao pedido e devoluções.',
      mandateSubscriptionTrial:
        'Ao clicar em "{buttonLabel}", autoriza a Polar Software, Inc., o nosso revendedor online e comerciante de registo, a cobrar o montante indicado acima no seu método de pagamento selecionado no final do seu período de teste e em cada data de faturação subsequente até que cancele, e concorda com os {buyerTermsLink}. Pode cancelar a qualquer momento antes do final do seu período de teste para evitar a cobrança.',
      mandateSubscription:
        'Ao clicar em "{buttonLabel}", autoriza a Polar Software, Inc., o nosso revendedor online e comerciante de registo, a cobrar imediatamente o montante indicado acima no seu método de pagamento selecionado e a cobrar o mesmo montante em cada data de faturação subsequente até que cancele, e concorda com os {buyerTermsLink}.',
      buyerTermsLink: 'Termos de Compra',
      mandateOneTime:
        'Ao clicar em "{buttonLabel}", autoriza a Polar Software, Inc., o nosso revendedor online e comerciante registado, a cobrar o montante indicado acima no seu método de pagamento selecionado e concorda com os {buyerTermsLink}. Esta é uma cobrança única.',
      mandateSubscriptionTrialDiscounted:
        'Ao clicar em "{buttonLabel}", autoriza a Polar Software, Inc., o nosso revendedor online e comerciante registado, a debitar no método de pagamento selecionado o valor com desconto acima indicado no final do período experimental e, após o fim do desconto, o preço normal em cada data de cobrança, até cancelar, e concorda com os {buyerTermsLink}. Pode cancelar a qualquer momento antes do fim do período experimental para evitar ser cobrado.',
      mandateSubscriptionDiscounted:
        'Ao clicar em "{buttonLabel}", autoriza a Polar Software, Inc., o nosso revendedor online e comerciante registado, a debitar imediatamente no método de pagamento selecionado o valor com desconto acima indicado e, após o fim do desconto, o preço normal em cada data de cobrança, até cancelar, e concorda com os {buyerTermsLink}.',
    },
    form: {
      email: 'E-mail',
      cardholderName: 'Nome do titular',
      purchasingAsBusiness: 'Estou comprando uma empresa',
      businessName: 'Nome da empresa',
      billingAddress: {
        label: 'Endereço de cobrança',
        line1: 'Endereço',
        line2: 'Complemento',
        postalCode: 'CEP',
        city: 'Cidade',
        country: 'País',
        state: 'Distrito',
        province: 'Província',
        stateProvince: 'Distrito / Província',
      },
      taxId: 'NIF',
      discountCode: 'Código de desconto',
      optional: 'Opcional',
      apply: 'Aplicar',
      fieldRequired: 'Este campo é obrigatório',
      billingDetails: 'Dados da Empresa',
      addDiscountCode: 'Adicionar código de desconto',
    },
    pricing: {
      subtotal: 'Subtotal',
      taxableAmount: 'Valor tributável',
      taxes: 'Impostos',
      free: 'Grátis',
      payWhatYouWant: 'Pague quanto quiser',
      total: 'Total',
      additionalMeteredUsage: 'Uso adicional',
      dueToday: 'A pagar hoje',
      discount: {
        until: 'Até {date}',
      },
      everyInterval: {
        day: {
          '=1': 'Diário',
          '=2': 'A cada 2 dias',
          other: 'A cada # dias',
          _mode: 'plural',
        },
        week: {
          '=1': 'Semanal',
          '=2': 'A cada 2 semanas',
          other: 'A cada # semanas',
          _mode: 'plural',
        },
        month: {
          '=1': 'Mensal',
          '=2': 'A cada 2 meses',
          other: 'A cada # meses',
          _mode: 'plural',
        },
        year: {
          '=1': 'Anual',
          '=2': 'A cada 2 anos',
          other: 'A cada # anos',
          _mode: 'plural',
        },
      },
      perSeat: 'por utilizador',
      seats: {
        label: 'Licenças',
        numberOfSeats: 'Número de licenças',
        count: {
          '=1': '# licença',
          other: '# licenças',
          _mode: 'plural',
        },
        range: '{min} - {max} licenças',
        minimum: 'Mínimo de {min} licenças',
        maximum: 'Máximo de {max} licenças',
        updateFailed: 'Não foi possível atualizar as licenças',
        included: {
          '=1': '1 licença incluída',
          other: '# licenças incluídas',
          _mode: 'plural',
        },
      },
      inclTax: 'IVA (incluído)',
      basePrice: 'Preço base',
      perUnit: 'por {unitLabel}',
      units: {
        label: '{unitLabelPlural}',
        numberOfUnits: 'Número de {unitLabelPlural}',
        count: {
          '=1': '# {unitLabel}',
          other: '# {unitLabelPlural}',
          _mode: 'plural',
        },
        updateFailed: 'Não foi possível atualizar as unidades',
        range: '{min} - {max} {unitLabelPlural}',
        minimum: 'Mínimo de {min} {unitLabelPlural}',
        maximum: 'Máximo de {max} {unitLabelPlural}',
      },
      meteredChargesMayApply:
        'Podem aplicar-se custos adicionais por utilização',
      meteredIncluded: '{units} incluídos',
      meterUnits: {
        token: 'tokens',
        scalar: 'unidades',
      },
      firstPayment: 'Primeiro pagamento',
      totalAfterTrial: 'Total após o período experimental',
      tiers: {
        from: 'A partir de',
        range: '{from}–{to}',
        andAbove: '{from}+',
        volumeExplainer:
          'Todo o consumo é faturado à tarifa da faixa em que se enquadra',
      },
    },
    trial: {
      hero: {
        free: {
          day: {
            '=1': '# dia grátis',
            other: '# dias grátis',
            _mode: 'plural',
          },
          month: {
            '=1': '# mês grátis',
            other: '# meses grátis',
            _mode: 'plural',
          },
          year: {
            '=1': '# ano grátis',
            other: '# anos grátis',
            _mode: 'plural',
          },
        },
        intervalSuffix: {
          day: '/dia',
          week: '/semana',
          month: '/mês',
          year: '/ano',
        },
        then: 'Depois',
        startingDate: 'a partir de {date}',
        freeUntil: 'Grátis até {date}',
      },
    },
    pwywForm: {
      label: 'Defina um preço justo',
      minimum: 'Mínimo de {amount}',
      amountMinimum: 'O valor deve ser de pelo menos {min}',
      amountFreeOrMinimum: 'O valor deve ser {zero} ou pelo menos {min}',
    },
    productSwitcher: {
      billedRecurring: 'Cobrado {frequency}',
      oneTimePurchase: 'Pagamento único',
      fromPrefix: 'A partir de',
    },
    benefits: {
      granting: 'Liberando benefícios...',
      requestNewInvite: 'Solicitar novo convite',
      retryIn: {
        '=1': 'Tente novamente em # segundo',
        other: 'Tente novamente em # segundos',
        _mode: 'plural',
      },
      connectNewAccount: 'Conectar nova conta',
      requestMyInvite: 'Solicitar meu convite',
      github: {
        connect: 'Conectar conta do GitHub',
        goTo: 'Ir para {repository}',
        selectAccount: 'Selecione uma conta do GitHub',
      },
      discord: {
        connect: 'Conectar conta do Discord',
        open: 'Abrir Discord',
        selectAccount: 'Selecione uma conta do Discord',
      },
      licenseKey: {
        copy: 'Copiar',
        copiedToClipboard: 'Copiado para a área de transferência',
        copiedToClipboardDescription:
          'A chave de licença foi copiada para a área de transferência',
        loading: 'Carregando...',
        status: 'Status',
        statusGranted: 'Concedida',
        statusRevoked: 'Revogada',
        statusDisabled: 'Desativada',
        usage: 'Uso',
        validations: 'Validações',
        validatedAt: 'Validada em',
        neverValidated: 'Nunca validada',
        expiryDate: 'Data de expiração',
        noExpiry: 'Sem expiração',
        activations: 'Ativações',
        activationDeleted: 'Ativação da chave de licença excluída',
        activationDeletedDescription: 'Ativação excluída com sucesso',
        activationDeactivationFailed: 'Falha na desativação',
        copyFailed: 'Falha ao copiar',
      },
      slackSharedChannel: {
        connected: 'Ligado ao seu espaço de trabalho Slack.',
        connectedChannel:
          'Ligado ao seu espaço de trabalho Slack no canal {channel}.',
        inviteSent: 'Convite enviado para {email}.',
        channel: 'Canal: {channel}.',
        openLinkToAccept: 'Abra a ligação para aceitar no Slack.',
        acceptFromEmail:
          'Aceite-o a partir do email do convite ou dos seus pedidos do Slack Connect.',
        openInvite: 'Abrir convite do Slack',
        provisioning:
          'A configurar o seu canal do Slack para {email}... Deverá receber um convite na sua caixa de entrada em breve.',
        setupFailed:
          'Não foi possível configurar o seu canal do Slack com {email}. Verifique o email e tente novamente, ou contacte o vendedor se continuar a falhar.',
        enterEmail:
          'Introduza o email de um administrador no seu espaço de trabalho Slack. Ele irá receber um convite do Slack Connect para um canal privado.',
        emailPlaceholder: 'slack-admin@yourcompany.com',
        tryAgain: 'Tentar novamente',
        requestInvite: 'Pedir convite do Slack',
      },
      downloadables: {
        sessionExpiredTitle: 'A sua sessão expirou',
        sessionExpiredDescription:
          'Inicie sessão novamente para transferir os seus ficheiros.',
        signInAgain: 'Iniciar sessão novamente',
      },
    },
    confirmation: {
      confirmPayment: 'Confirmar pagamento',
      processingTitle: 'Estamos processando seu pedido',
      failedTitle: 'Ocorreu um problema ao processar seu pedido',
      processingDescription: 'Aguarde enquanto confirmamos seu pagamento.',
      failedDescription: 'Tente novamente ou entre em contato com o suporte.',
      successTitle: 'Obrigado pela sua encomenda!',
      successDescription: 'Agora já tem acesso a {product}.',
      completeInPayingApp:
        'Conclua a autenticação na aplicação que utilizou para pagar.',
      accessPurchase: 'Aceder à sua compra',
    },
    loading: {
      processingOrder: 'Processando pedido...',
      processingPayment: 'Processando pagamento',
      paymentSuccessful: 'Pagamento realizado! Preparando seus produtos...',
      confirmationTokenFailed:
        'Falha ao criar token de confirmação, tente novamente mais tarde.',
      paymentNotCompleted: 'O pagamento não foi concluído. Tente novamente.',
      paymentFormNotLoaded:
        'O formulário de pagamento não foi carregado. Atualize a página e tente novamente.',
      confirmFailed: 'Algo correu mal, tente novamente.',
    },
    cta: {
      startTrial: 'Começar teste',
      subscribeNow: 'Assinar agora',
      payNow: 'Pagar agora',
      getFree: 'Obter grátis',
      paymentsUnavailable: 'Pagamentos indisponíveis no momento',
    },
    productDescription: {
      readMore: 'Ler mais',
    },
    trialUnavailable: {
      title: 'Não há avaliação gratuita para esta compra',
      description:
        'Já utilizou uma avaliação gratuita para este produto, por isso será cobrado hoje. Continue abaixo para concluir a compra.',
    },
    orderSummary: 'Resumo da encomenda',
  },
  intervals: {
    short: {
      day: {
        '=1': 'dia',
        other: '# dias',
        _mode: 'plural',
      },
      week: {
        '=1': 'sem',
        other: '# sem',
        _mode: 'plural',
      },
      month: {
        '=1': 'mês',
        other: '# meses',
        _mode: 'plural',
      },
      year: {
        '=1': 'ano',
        other: '# anos',
        _mode: 'plural',
      },
    },
  },
  benefitTypes: {
    custom: 'Personalizado',
    license_keys: 'Chaves de licença',
    github_repository: 'Acesso a repositório GitHub',
    discord: 'Convite do Discord',
    downloadables: 'Download de arquivos',
    meter_credit: 'Créditos de uso',
    feature_flag: 'Feature flag',
    slack_shared_channel: 'Canal partilhado do Slack',
  },
  embedPaymentMethod: {
    title: 'Adicionar método de pagamento',
    close: 'Fechar',
    submit: 'Adicionar método de pagamento',
    processing: 'A adicionar método de pagamento…',
    fallbackError: 'Algo correu mal. Tente novamente.',
    errors: {
      invalidRequest: 'Faltam parâmetros obrigatórios.',
      unauthorized: 'Sessão expirou.',
      processingFailed:
        'Não foi possível processar o método de pagamento. Tente novamente.',
      unknown: 'Algo correu mal.',
    },
  },
} as const

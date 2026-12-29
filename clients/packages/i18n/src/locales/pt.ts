export default {
  checkout: {
    footer: {
      poweredBy: 'Desenvolvido por',
      merchantOfRecord:
        'Este pedido é processado pela Polar, nossa parceira de vendas online, responsável pela cobrança, suporte ao pedido e devoluções.',
      mandateSubscriptionTrial:
        'Ao clicar em "{buttonLabel}", você autoriza a Polar Software, Inc., nossa revendedora online e comerciante responsável, a cobrar o valor mostrado acima no seu método de pagamento selecionado no final do seu período de teste e em cada data de cobrança subsequente até que você cancele, e concorda com os {buyerTermsLink}. Você pode cancelar a qualquer momento antes do final do seu teste para evitar a cobrança.',
      mandateSubscription:
        'Ao clicar em "{buttonLabel}", você autoriza a Polar Software, Inc., nossa revendedora online e comerciante responsável, a cobrar imediatamente o valor mostrado acima no seu método de pagamento selecionado e a cobrar o mesmo valor em cada data de cobrança subsequente até que você cancele, e concorda com os {buyerTermsLink}.',
      buyerTermsLink: 'Termos de Compra',
      mandateOneTime:
        'Ao clicar em "{buttonLabel}", você autoriza a Polar Software, Inc., nossa revendedora online e vendedora oficial, a cobrar o valor mostrado acima na sua forma de pagamento selecionada e concorda com os {buyerTermsLink}. Esta é uma cobrança única.',
      mandateSubscriptionTrialDiscounted:
        'Ao clicar em "{buttonLabel}", você autoriza a Polar Software, Inc., nossa revendedora online e comerciante responsável, a cobrar do método de pagamento selecionado o valor com desconto exibido acima ao final do seu período de teste, e o preço regular em cada data de cobrança após o término do desconto, até que você cancele, e concorda com os {buyerTermsLink}. Você pode cancelar a qualquer momento antes do fim do período de teste para evitar a cobrança.',
      mandateSubscriptionDiscounted:
        'Ao clicar em "{buttonLabel}", você autoriza a Polar Software, Inc., nossa revendedora online e comerciante responsável, a cobrar imediatamente do método de pagamento selecionado o valor com desconto exibido acima, e o preço regular em cada data de cobrança após o término do desconto, até que você cancele, e concorda com os {buyerTermsLink}.',
    },
    form: {
      email: 'E-mail',
      cardholderName: 'Nome do titular',
      purchasingAsBusiness: 'Estou comprando como uma empresa',
      businessName: 'Nome da empresa',
      billingAddress: {
        label: 'Endereço de cobrança',
        line1: 'Endereço',
        line2: 'Complemento',
        postalCode: 'CEP',
        city: 'Cidade',
        country: 'País',
        state: 'Estado',
        province: 'Província',
        stateProvince: 'Estado / Província',
      },
      taxId: 'CNPJ',
      discountCode: 'Código de desconto',
      optional: 'Opcional',
      apply: 'Aplicar',
      fieldRequired: 'Este campo é obrigatório',
      billingDetails: 'Dados da empresa',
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
      perSeat: 'por usuário',
      seats: {
        label: 'Usuários',
        numberOfSeats: 'Número de usuários',
        count: {
          '=1': '# usuário',
          other: '# usuários',
          _mode: 'plural',
        },
        range: '{min} - {max} usuários',
        minimum: 'Mínimo de {min} usuários',
        maximum: 'Máximo de {max} usuários',
        updateFailed: 'Falha ao atualizar os usuários',
        included: {
          '=1': '1 usuário incluído',
          other: '# usuários incluídos',
          _mode: 'plural',
        },
      },
      inclTax: 'Impostos (inclusos)',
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
        updateFailed: 'Falha ao atualizar as unidades',
        range: '{min} - {max} {unitLabelPlural}',
        minimum: 'Mínimo de {min} {unitLabelPlural}',
        maximum: 'Máximo de {max} {unitLabelPlural}',
      },
      meteredChargesMayApply:
        'Cobranças adicionais por uso podem ser aplicadas',
      meteredIncluded: '{units} incluídos',
      meterUnits: {
        token: 'tokens',
        scalar: 'unidades',
      },
      firstPayment: 'Primeiro pagamento',
      totalAfterTrial: 'Total após o teste',
      tiers: {
        from: 'A partir de',
        range: '{from}–{to}',
        andAbove: '{from}+',
        volumeExplainer:
          'Todo o uso é cobrado pela tarifa da faixa em que se enquadra',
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
        connected: 'Conectado ao seu workspace do Slack.',
        connectedChannel:
          'Conectado ao seu workspace do Slack no canal {channel}.',
        inviteSent: 'Convite enviado para {email}.',
        channel: 'Canal: {channel}.',
        openLinkToAccept: 'Abra o link para aceitar no Slack.',
        acceptFromEmail:
          'Aceite pelo e-mail de convite ou nas suas solicitações do Slack Connect.',
        openInvite: 'Abrir convite do Slack',
        provisioning:
          'Configurando seu canal do Slack para {email}... Você deve receber um convite na sua caixa de entrada em breve.',
        setupFailed:
          'Não foi possível configurar seu canal do Slack com {email}. Verifique o e-mail e tente novamente, ou entre em contato com o vendedor se o erro continuar.',
        enterEmail:
          'Digite o e-mail de um administrador do seu workspace do Slack. Ele receberá um convite do Slack Connect para um canal privado.',
        emailPlaceholder: 'slack-admin@yourcompany.com',
        tryAgain: 'Tentar novamente',
        requestInvite: 'Solicitar convite do Slack',
      },
      downloadables: {
        sessionExpiredTitle: 'Sua sessão expirou',
        sessionExpiredDescription: 'Entre novamente para baixar seus arquivos.',
        signInAgain: 'Entrar novamente',
      },
    },
    confirmation: {
      confirmPayment: 'Confirmar pagamento',
      processingTitle: 'Estamos processando seu pedido',
      failedTitle: 'Ocorreu um problema ao processar seu pedido',
      processingDescription: 'Aguarde enquanto confirmamos seu pagamento.',
      failedDescription: 'Tente novamente ou entre em contato com o suporte.',
      successTitle: 'Obrigado pela sua compra!',
      successDescription: 'Agora você tem acesso a {product}.',
      completeInPayingApp:
        'Conclua a autenticação no app que você usou para pagar.',
      accessPurchase: 'Acesse sua compra',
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
      confirmFailed: 'Algo deu errado. Tente novamente.',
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
      title: 'Sem teste grátis para esta compra',
      description:
        'Você já usou um teste grátis para este produto, então a cobrança será feita hoje. Continue abaixo para concluir sua compra.',
    },
    orderSummary: 'Resumo do pedido',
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
    slack_shared_channel: 'Canal compartilhado do Slack',
  },
  embedPaymentMethod: {
    title: 'Adicionar forma de pagamento',
    close: 'Fechar',
    submit: 'Adicionar forma de pagamento',
    processing: 'Adicionando forma de pagamento…',
    fallbackError: 'Algo deu errado. Tente novamente.',
    errors: {
      invalidRequest: 'Parâmetros obrigatórios ausentes.',
      unauthorized: 'Sessão expirada.',
      processingFailed:
        'Não foi possível processar a forma de pagamento. Tente novamente.',
      unknown: 'Algo deu errado.',
    },
  },
} as const

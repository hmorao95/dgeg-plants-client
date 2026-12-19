API reference
=============

Client
------

.. autoclass:: dgeg_plants.DgegPlantsClient
   :members: layers, fields, count, counts, records, to_file
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url,
           default_timeout, rate_limit, default_rate, throttle_key, retry_policy,
           logger, error_class, key_env, key_params, key_header, key_required,
           missing_key_message, response_encoding, default_cache_ttl,
           force_user_agent, announce_each_attempt, default_connect_timeout,
           rate_limits, session_headers, adapter_retry_args, retry_methods,
           adapter_raise_on_status, retry_class, refused_statuses,
           throttle_redirects, caller_session, key_repr_name,
           chain_transport_cause, session_user_agent, live_retry_policy,
           give_up_on_last, announce_retry_kinds

.. autodata:: dgeg_plants.ROOT

.. autodata:: dgeg_plants.RATE_LIMIT
   :no-value:

.. autodata:: dgeg_plants.PAGE_SIZE

Layers
------

.. automodule:: dgeg_plants.layers

.. autoclass:: dgeg_plants.layers.Layer
   :members:

.. autodata:: dgeg_plants.layers.LAYERS
   :no-value:

.. autofunction:: dgeg_plants.layers.layer_of

.. autofunction:: dgeg_plants.layers.where_clause

.. autofunction:: dgeg_plants.layers.sql_text

Exceptions
----------

.. autoexception:: dgeg_plants.DgegPlantsError
   :show-inheritance:

.. autoexception:: dgeg_plants.DgegPlantsHTTPError
   :show-inheritance:

.. autoexception:: dgeg_plants.QueryError
   :show-inheritance:

.. autoexception:: dgeg_plants.BlockedError
   :show-inheritance:

Command line
------------

.. autofunction:: dgeg_plants.cli.main

.. autofunction:: dgeg_plants.cli.cli

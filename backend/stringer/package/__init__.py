"""The published package: ``stringer package`` builds one static directory from a notebook and
``stringer reproduce`` checks it from the package alone. The format is
``stringer-package/1``.

Standard library only: the base install runs both commands with no third-party packages.

What the feature backends call:

- ``collect.collect(root, require_signoff=…, snap=…)`` (``collect``), ``collect.preflight``,
  ``collect.read_figures``, ``collect.safe_join``, ``collect.sources_for``
- ``build.build_package(plan, out=…, draft=…, actor=…, correct=…, previous=…, now=…)``,
  ``build.Refused``, ``build.prior_releases``, ``build.explorations``
- ``reproduce.reproduce(dir)``, ``reproduce.format_report``
- ``records.read_rights``, ``records.decide_source``, ``records.decide_figure``,
  ``records.read_derivations``, ``records.DERIVATIONS_FILE``
- ``pins.*`` (``pallet_available``, ``pallet_runner``, ``pallet_message``, ``pin_file``,
  ``pinned_rows``, ``read_pins``, ``read_show``, ``release_info``, ``show_cache_file``,
  ``store_dir``, ``valid_pin``), ``tables.tables_in``, ``tables.zip_entries``
- ``cli.run(command, argv)`` for the ``stringer`` command line.
"""
